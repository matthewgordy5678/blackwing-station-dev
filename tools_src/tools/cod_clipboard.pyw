"""cod_clipboard.pyw - Blackwing Unified Cross-Game Copy & Paste GUI (all 9 CoD targets).

Copy maps, characters, weapons, models, textures, and maker assets from any supported CoD game
and paste them into any other supported CoD game with automatic compatibility checks and
dependency conversion. Never launches BO7 or any game.
"""
from __future__ import annotations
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
from pathlib import Path
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import cod_clipboard as CC  # noqa: E402
import cod_targets as CT  # noqa: E402


def selection_defaults(path: str, current_kind: str, current_name: str) -> tuple[str, str]:
    """Infer the map workflow and title when the user selects one Radiant map file."""
    chosen = Path(path)
    if chosen.suffix.casefold() != ".map":
        return current_kind, current_name
    name = current_name.strip()
    if not name or name.casefold() in {"blackwing_asset", "imported_map"}:
        name = chosen.stem
    return "map", name


class ClipboardApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Blackwing Cross-Game Copy & Paste (All 9 CoDs)")
        self.geometry("920x640")
        self.configure(bg="#111622")
        self._events: queue.Queue[tuple] = queue.Queue()
        self._worker: threading.Thread | None = None
        self._cancel_event: threading.Event | None = None
        self._close_when_done = False
        self._build_ui()
        self._refresh_games()
        self._refresh_clipboard()
        self._refresh_compatibility()
        self.after(100, self._drain_events)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TFrame", background="#111622")
        style.configure("TLabel", background="#111622", foreground="#e6edf7", font=("Segoe UI", 10))
        style.configure("Header.TLabel", background="#111622", foreground="#6dd3ff", font=("Segoe UI", 13, "bold"))
        style.configure("TButton", font=("Segoe UI", 10, "bold"))

        top = ttk.Frame(self, padding=10)
        top.pack(fill="x")
        ttk.Label(top, text="BLACKWING CROSS-GAME COPY & PASTE", style="Header.TLabel").pack(side="left")
        ttk.Button(top, text="Detect Games", command=self._refresh_games).pack(side="right", padx=4)

        self.games_lbl = ttk.Label(self, text="Detecting installed Call of Duty targets...", wraplength=880)
        self.games_lbl.pack(fill="x", padx=12, pady=(0, 8))

        # Copy panel
        cp = ttk.LabelFrame(self, text="1. Copy Asset / Maker Item", padding=10)
        cp.pack(fill="x", padx=12, pady=6)

        row1 = ttk.Frame(cp)
        row1.pack(fill="x", pady=3)
        ttk.Label(row1, text="Kind:").pack(side="left")
        self.kind_var = tk.StringVar(value="character")
        kind_combo = ttk.Combobox(row1, textvariable=self.kind_var, values=CC.SUPPORTED_KINDS, width=16, state="readonly")
        kind_combo.pack(side="left", padx=6)

        ttk.Label(row1, text="Source Game:").pack(side="left", padx=(10, 0))
        self.src_var = tk.StringVar(value="bo3")
        source_choices = list(CT.SUPPORTED_CODS) + ["own", "blender", "bo4", "cw", "vg", "mw2019", "mw2022", "mw2023", "bo6"]
        source_combo = ttk.Combobox(row1, textvariable=self.src_var, values=source_choices, width=12, state="readonly")
        source_combo.pack(side="left", padx=6)

        ttk.Label(row1, text="Name:").pack(side="left", padx=(10, 0))
        self.name_var = tk.StringVar(value="blackwing_asset")
        ttk.Entry(row1, textvariable=self.name_var, width=34).pack(side="left", padx=6)
        ttk.Button(row1, text="Find in BO3", command=self._find_bo3).pack(side="left", padx=3)
        ttk.Button(row1, text="All of BO3...", command=self._bulk_window).pack(side="left", padx=3)

        ttk.Label(cp, text="BO3 to BO7: leave the path empty and type a BO3 name, or a part of it and Find. Example: zm_zod, c_zom_der_zombie_body1, wpn_t7_zmb_hd_thundergun_world").pack(anchor="w")
        row2 = ttk.Frame(cp)
        row2.pack(fill="x", pady=3)
        ttk.Label(row2, text="Asset or map path:").pack(side="left")
        self.path_var = tk.StringVar()
        ttk.Entry(row2, textvariable=self.path_var, width=48).pack(side="left", padx=6)
        ttk.Button(row2, text="File...", command=self._browse).pack(side="left", padx=3)
        ttk.Button(row2, text="Map folder...", command=self._browse_map_project).pack(side="left", padx=3)
        ttk.Button(row2, text="Asset folder...", command=self._browse_asset_folder).pack(side="left", padx=3)
        ttk.Button(row2, text="Copy to Clipboard", command=self._do_copy).pack(side="right", padx=4)

        # Paste panel
        pp = ttk.LabelFrame(self, text="2. Paste & Convert to Target Game", padding=10)
        pp.pack(fill="x", padx=12, pady=6)

        prow = ttk.Frame(pp)
        prow.pack(fill="x", pady=3)
        ttk.Label(prow, text="Target Game:").pack(side="left")
        self.dst_var = tk.StringVar(value="godot4")
        target_combo = ttk.Combobox(prow, textvariable=self.dst_var, values=list(CT.SUPPORTED_CODS) + ["godot4"], width=10, state="readonly")
        target_combo.pack(side="left", padx=6)
        ttk.Button(prow, text="Check Compatibility", command=lambda: self._do_paste(check_only=True)).pack(side="left", padx=6)
        ttk.Button(prow, text="Paste to Staging", command=lambda: self._do_paste(check_only=False, install_live=False)).pack(side="left", padx=6)
        ttk.Button(prow, text="Paste & Install to Game", command=lambda: self._do_paste(check_only=False, install_live=True)).pack(side="left", padx=6)
        ttk.Button(prow, text="Clear Clipboard", command=self._do_clear).pack(side="right", padx=4)

        quick = ttk.Frame(pp)
        quick.pack(fill="x", pady=(8, 2))
        ttk.Label(quick, text="Output folder:").pack(side="left")
        self.out_var = tk.StringVar()
        ttk.Entry(quick, textvariable=self.out_var, width=58).pack(side="left", padx=6)
        ttk.Button(quick, text="Choose...", command=self._browse_output).pack(side="left", padx=3)
        self.quick_button = ttk.Button(quick, text="COPY → CONVERT → BUILD PACKAGE", command=self._quick_transfer)
        self.quick_button.pack(side="left", padx=(8, 3))
        self.cancel_button = ttk.Button(quick, text="Cancel", command=self._cancel_transfer, state="disabled")
        self.cancel_button.pack(side="left", padx=3)
        self.progress = ttk.Progressbar(pp, mode="determinate", maximum=100)
        self.progress.pack(fill="x", pady=(5, 0))
        self.status_var = tk.StringVar(value="Ready. Native BO7 map loading remains unverified.")
        ttk.Label(pp, textvariable=self.status_var).pack(anchor="w", pady=(3, 0))
        for variable in (self.kind_var, self.src_var, self.dst_var, self.path_var):
            variable.trace_add("write", lambda *_args: self._refresh_compatibility())

        # Clipboard list + log
        mid = ttk.PanedWindow(self, orient="vertical")
        mid.pack(fill="both", expand=True, padx=12, pady=6)

        self.tree = ttk.Treeview(mid, columns=("id", "kind", "from", "name", "copied"), show="headings", height=7)
        for col, w in (("id", 90), ("kind", 110), ("from", 80), ("name", 260), ("copied", 180)):
            self.tree.heading(col, text=col.upper())
            self.tree.column(col, width=w)
        mid.add(self.tree, weight=1)

        self.log = tk.Text(mid, height=10, bg="#0a0e16", fg="#cde7ff", font=("Consolas", 9))
        mid.add(self.log, weight=1)

    def _append_log(self, text: str) -> None:
        self.log.insert("end", text + "\n")
        self.log.see("end")

    def _browse(self) -> None:
        p = filedialog.askopenfilename(title="Pick Asset / Map / Texture / Model File")
        if p:
            kind, name = selection_defaults(p, self.kind_var.get(), self.name_var.get())
            self.kind_var.set(kind)
            self.name_var.set(name)
            self.path_var.set(p)

    def _by_name(self) -> bool:
        """BO3 -> BO7 without a file: the tool gets the original out of the owner's BO3"""
        return (not self.path_var.get().strip() and self.src_var.get() == "bo3" and self.dst_var.get() == "bo7"
                and self.kind_var.get() in ("map", "character", "weapon", "model"))

    def _find_bo3(self) -> None:
        kind, text = self.kind_var.get(), self.name_var.get().strip()
        if kind not in ("map", "character", "weapon", "model") or len(text) < 3:
            messagebox.showinfo("Find in BO3", "Pick map, character, weapon or model and type at least 3 letters of the name.")
            return
        if self._worker and self._worker.is_alive():
            return
        self.status_var.set("Looking in Black Ops III, the first time can take some minutes...")

        def run() -> None:
            try:
                import bo3_fetch
                s = bo3_fetch.Source()
                try:
                    self._events.put(("found", s.find(kind, text)))
                finally:
                    s.close()
            except Exception as exc:  # noqa: BLE001
                self._events.put(("error", str(exc)))

        self._worker = threading.Thread(target=run, name="BlackwingFindBO3", daemon=True)
        self._worker.start()

    def _bulk_window(self) -> None:
        """12-04: many at once. Gun packs (bo3_weapon_pack.py) and whole maps (bo3_all_maps.py); what is finished is skipped, so it can be stopped any time"""
        import bo3_all_maps as A
        import bo3_weapon_pack as P
        w = tk.Toplevel(self)
        w.title("All of BO3 to BO7")
        ttk.Label(w, justify="left", wraplength=520, text="Pick what to build (Ctrl or Shift for more than one). Guns: original models with magazines and one script for all. "
                  "Maps: original look in pieces, one map is hours of work and some GB. A map from here has no solid walls: for that use Map Maker > Look of this map.").pack(padx=10, pady=8)
        rows = [("guns", k, "Guns: %s (%d)" % (k, len(v))) for k, v in P.PACKS.items()] + [("map", k, "Map: " + v) for k, v in A.NAMES.items()]
        box = tk.Listbox(w, selectmode="extended", width=60, height=len(rows))
        box.pack(fill="both", expand=True, padx=10)
        for r in rows:
            box.insert("end", r[2])

        def go() -> None:
            picked = [rows[i] for i in box.curselection()]
            if picked:
                w.destroy()
                self._bulk_start(picked)
        ttk.Button(w, text="Build the picked ones", command=go).pack(pady=8)

    def _bulk_start(self, picked: list) -> None:
        if self._worker and self._worker.is_alive():
            return
        out = self.out_var.get().strip() or r"E:\zm_bo7_custom_ff"
        self._cancel_event = stop = threading.Event()
        self._set_transfer_busy(True)
        say = lambda *a: self._events.put(("log", " ".join(str(x) for x in a)))

        def run() -> None:
            import bo3_all_maps as A
            import bo3_weapon_pack as P
            bad, done, A.say = [], [], say
            try:
                for i, (what, key, shown) in enumerate(picked):
                    if stop.is_set():
                        break
                    self._events.put(("progress", i, len(picked), shown))
                    try:
                        if what == "guns":
                            done.append(P.build(key, out, log=say))
                        elif A.export([key], out, 60):
                            bad.append(shown)
                        else:
                            while not stop.is_set() and A.build([key], out, 1, 60):      # one piece at a time, so Cancel works
                                pass
                            done.append(shown)
                    except Exception as exc:  # noqa: BLE001
                        say(shown, "FAILED:", exc)
                        bad.append(shown)
                if any(x[0] == "guns" for x in picked) and done:
                    say("script for all guns: %s (%d guns)" % P.script(out))
                self._events.put(("done", {"ok": not bad, "out": out, "error": "Did not work: " + ", ".join(bad) if bad else "", "conversion_status": "stopped" if stop.is_set() else "built, not installed", "built": [str(x) for x in done]}))
            except Exception as exc:  # noqa: BLE001
                self._events.put(("error", str(exc)))

        self._worker = threading.Thread(target=run, name="BlackwingBulk", daemon=True)
        self._worker.start()

    def _show_found(self, names: list) -> None:
        self.status_var.set("%d names found in Black Ops III." % len(names))
        if not names:
            messagebox.showinfo("Find in BO3", "Nothing with that name. Try a shorter part of it.")
            return
        w = tk.Toplevel(self)
        w.title("Found in Black Ops III: double click one")
        box = tk.Listbox(w, width=60, height=min(25, len(names)))
        box.pack(fill="both", expand=True, padx=8, pady=8)
        for n in names:
            box.insert("end", n)

        def take(_event=None) -> None:
            if box.curselection():
                self.name_var.set(box.get(box.curselection()[0]))
                self.path_var.set("")
                w.destroy()
        box.bind("<Double-Button-1>", take)
        box.bind("<Return>", take)

    def _browse_map_project(self) -> None:
        p = filedialog.askdirectory(title="Choose a map project folder containing Radiant .map files")
        if p:
            self.kind_var.set("map")
            self.path_var.set(p)

    def _browse_asset_folder(self) -> None:
        p = filedialog.askdirectory(title="Choose an exported model or asset folder")
        if p:
            self.path_var.set(p)

    def _browse_output(self) -> None:
        p = filedialog.askdirectory(title="Choose package output folder")
        if p:
            self.out_var.set(p)

    def _refresh_games(self) -> None:
        infos = CT.detect_all_cods()
        bits = [f"{i.id.upper()}: {'FOUND' if i.detected else 'not installed'}" for i in infos]
        self.games_lbl.configure(text="Auto-Detected Targets (9 CoDs): " + "  |  ".join(bits))

    def _refresh_compatibility(self) -> None:
        if not hasattr(self, "status_var") or (self._worker and self._worker.is_alive()):
            return
        kind, source, target = self.kind_var.get(), self.src_var.get(), self.dst_var.get().lower()
        if kind == "auto":
            source_path = self.path_var.get().strip()
            if not source_path:
                self.status_var.set("Auto Detect handles supported map, model and texture files. Choose a source file, or select Map for a project folder.")
                return
            from bw_compat import detect_asset
            detected = detect_asset(source_path)
            resolved_kind = CC.AUTO_KIND_MAP.get(detected.get("kind"))
            if not resolved_kind:
                self.status_var.set(f"Detected {detected.get('kind')} ({detected.get('format') or 'unknown format'}); no direct copy adapter exists yet.")
                return
            kind = resolved_kind
        if target in ("godot4", "godot", "standalone"):
            if kind == "map":
                self.status_var.set("Standalone route: editable Radiant map export is available; this does not load the map in BO7.")
            else:
                self.status_var.set("Standalone importer in this tool currently handles maps; use the matching asset tool for other kinds.")
            return
        try:
            report = CT.check_compatibility(kind, source, target)
        except (KeyError, ValueError) as exc:
            self.status_var.set(f"Unsupported selection: {exc}")
            return
        warnings = report.get("warnings") or []
        verdict = report.get("verdict", "unverified")
        if target == "bo7" and kind == "map":
            note = ("Original BO3 look in pieces, no walls or floor to stand on yet." if source == "bo3" else
                    "Offline intermediate package only; original world loading is unverified.")
        elif target == "bo7" and kind == "model":
            note = ("Original BO3 look as a BO7 zone. Needs Stock Mod Zones." if source == "bo3" else
                    "Original model source can be preserved; native BO7 model registration is unverified.")
        elif warnings:
            note = warnings[0]
        else:
            note = "An offline target adapter is available; in-game loading is not certified."
        self.status_var.set(f"{source.upper()} → {target.upper()}: {verdict}. {note}")

    def _refresh_clipboard(self) -> None:
        for iid in self.tree.get_children():
            self.tree.delete(iid)
        cb = CC.list_clipboard()
        for it in cb.get("items") or []:
            self.tree.insert("", "end", iid=it["id"], values=(
                it["id"], it["kind"], it["from"].upper(), it["name"], it.get("copied_at", ""),
            ))

    def _selected_id(self) -> str | None:
        sel = self.tree.selection()
        return sel[0] if sel else None

    def _do_copy(self) -> None:
        try:
            it = CC.copy_asset(self.kind_var.get(), self.src_var.get(), self.name_var.get(), path=self.path_var.get() or None, meta={"fetch": True} if self._by_name() else None)
            self._append_log(f"COPIED [{it['id']}] {it['kind']} '{it['name']}' from {it['from'].upper()}")
            self._refresh_clipboard()
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Copy Failed", str(e))

    def _do_paste(self, check_only: bool = False, install_live: bool = False) -> None:
        try:
            r = CC.paste_asset(self.dst_var.get(), clip_id=self._selected_id(), check_only=check_only,
                               install_live=install_live, log=self._append_log)
            self._append_log(json.dumps(r, indent=2, default=str))
            if not r["ok"]:
                messagebox.showwarning("Incompatible", r.get("error") or "Transfer not supported for target game.")
            elif not check_only:
                inst = r.get("live_install") or {}
                extra = f"\n\nLive install: {inst.get('note', '')}" if install_live else ""
                messagebox.showinfo("Paste Complete (UNVERIFIED IN-GAME)", f"Exported to:\n{r.get('out')}{extra}\n\nNote: Not yet verified in-game.")
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Paste Failed", str(e))

    def _do_clear(self) -> None:
        CC.clear_clipboard()
        self._refresh_clipboard()
        self._append_log("Clipboard cleared.")

    def _set_transfer_busy(self, busy: bool) -> None:
        state = "disabled" if busy else "normal"
        self.quick_button.configure(state=state)
        self.cancel_button.configure(state="normal" if busy else "disabled")

    def _quick_transfer(self) -> None:
        if self._worker and self._worker.is_alive():
            return
        kind = self.kind_var.get().strip().lower()
        source_game = self.src_var.get().strip()
        target_game = self.dst_var.get().strip()
        name = self.name_var.get().strip()
        source_path = self.path_var.get().strip()
        if not name:
            messagebox.showerror("Missing name", "Enter a name for the copied asset or map.")
            return
        if kind in ("auto", "map", "model", "character", "weapon", "texture") and not source_path and not self._by_name():
            messagebox.showerror("Missing source", "Choose the original asset file or map project folder first.")
            return
        if kind == "map" and source_path and not Path(source_path).exists():
            messagebox.showerror("Source not found", "The selected map file or folder no longer exists.")
            return
        meta = {"fetch": True} if self._by_name() else None
        cancel_event = threading.Event()
        self._cancel_event = cancel_event
        output = self.out_var.get().strip() or None
        self.progress.configure(maximum=100, value=0)
        self.status_var.set("Copying source and preparing the target package...")
        self._set_transfer_busy(True)

        def log_from_worker(message: str) -> None:
            self._events.put(("log", str(message)))

        def report_progress(done: int, total: int, label: str) -> None:
            self._events.put(("progress", done, total, str(label)))

        def run() -> None:
            try:
                result = CC.copy_and_paste_asset(
                    kind, source_game, target_game, name, path=source_path or None, meta=meta,
                    out_dir=output, progress=report_progress, cancel=cancel_event.is_set,
                    log=log_from_worker,
                )
                self._events.put(("done", result))
            except Exception as exc:  # noqa: BLE001
                self._events.put(("error", str(exc)))

        self._worker = threading.Thread(target=run, name="BlackwingCopyPaste", daemon=True)
        self._worker.start()
        self._append_log(f"Started one-action transfer: {name} ({source_game} → {target_game}).")

    def _cancel_transfer(self) -> None:
        if self._cancel_event:
            self._cancel_event.set()
            self.status_var.set("Cancellation requested; finishing the current map safely...")

    def _drain_events(self) -> None:
        try:
            while True:
                event = self._events.get_nowait()
                if event[0] == "found":
                    self._show_found(event[1])
                elif event[0] == "log":
                    self._append_log(event[1])
                elif event[0] == "progress":
                    _tag, done, total, label = event
                    self.progress.configure(maximum=max(1, total), value=min(done, max(1, total)))
                    self.status_var.set(f"{done}/{total}: {label}")
                elif event[0] == "done":
                    result = event[1]
                    self._set_transfer_busy(False)
                    self._refresh_clipboard()
                    self._append_log(json.dumps(result, indent=2, default=str))
                    if result.get("ok"):
                        details = result.get("details") or {}
                        state = result.get("conversion_status", details.get("delivery", "package_prepared"))
                        self.status_var.set(f"Package prepared: {state}. Runtime loading is not implied.")
                        messagebox.showinfo(
                            "Package Prepared",
                            f"Output:\n{result.get('out')}\n\n"
                            f"Status: {state}\n\n"
                            "This confirms offline preparation only. It does not certify that the destination game can load the content.",
                        )
                    else:
                        self.status_var.set(result.get("error", "Transfer did not complete."))
                        messagebox.showwarning("Transfer Incomplete", result.get("error", "Check the report and log."))
                    if self._close_when_done:
                        self.destroy()
                elif event[0] == "error":
                    self._set_transfer_busy(False)
                    self.status_var.set("Transfer failed; see the error message.")
                    messagebox.showerror("Transfer Failed", event[1])
                    if self._close_when_done:
                        self.destroy()
        except queue.Empty:
            pass
        try:
            if self.winfo_exists():
                self.after(100, self._drain_events)
        except tk.TclError:
            return

    def _on_close(self) -> None:
        if self._worker and self._worker.is_alive():
            if messagebox.askyesno("Transfer running", "Cancel the current transfer and close the tool?"):
                self._close_when_done = True
                self._cancel_transfer()
            return
        self.destroy()


if __name__ == "__main__":
    ClipboardApp().mainloop()
