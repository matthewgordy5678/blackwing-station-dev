"""Blackwing Backup Manager - see every backup, what changed since, and undo (main pc helper BACKUP / UNDO, 11-29).

Double-click (or: py -3 backup_manager.pyw). Uses tools\\bw_backup.py for everything.

  Left:   every folder in <backups> (time, label, file count, size); total size at the top.
  Right:  the files inside, where each one goes back to, and how it compares with the file there now.
          Click a file to see the text diff (lua / gsc / json / py / md / txt ...).
  Restore selected files...   asks first, and backs up the current versions before writing (so it can be undone:
                              the undo backup shows up at the top of the list).
  Restore to a test folder... same, but writes under a folder you pick instead of the live mod (safe try-out).
  Old hand-made backups: where a file came from is a GUESS (shown in orange). Pick the place first with
  "Choose where it goes..." - a guess is never restored until you picked or accepted it.
  Clean up...                 lists backups older than N days and deletes them only after you say Yes. Never automatic.

It never starts or touches the game. Tkinter only (Python standard library).
"""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bw_backup as B  # noqa: E402

APP = "Blackwing Backup Manager"
BG = "#1b1f27"
PANEL = "#242a35"
FG = "#e8edf5"
DIM = "#9aa5b8"
ACCENT = "#38bdf8"
GOOD = "#4ade80"
WARN = "#fbbf24"
BAD = "#f87171"

CONF_TEXT = {"manifest": "known (its manifest)", "notes": "GUESS (named in its README)",
             "path": "GUESS (folder + name match)", "name": "GUESS (name match)",
             "ambiguous": "GUESS? several places - choose", "none": "unknown - choose", "bw": "known",
             "picked": "picked by you"}


class App:
    def __init__(self, root):
        self.root = root
        root.title(APP)
        root.geometry("1380x820")
        root.configure(bg=BG)
        self.q = queue.Queue()
        self.backups = []
        self.files = []          # rows for the selected backup
        self.cur = None          # selected backup entry
        self.picked = {}         # (backup id, stored) -> target chosen by the user (legacy)
        self.status_gen = 0
        self.style()
        self.build()
        self.root.after(60, self.pump)
        self.refresh()

    # ---------------------------------------------------------------------------------------- look
    def style(self):
        s = ttk.Style(self.root)
        try:
            s.theme_use("clam")
        except tk.TclError:
            pass
        s.configure(".", background=BG, foreground=FG, fieldbackground=PANEL)
        s.configure("TFrame", background=BG)
        s.configure("TLabel", background=BG, foreground=FG)
        s.configure("Dim.TLabel", foreground=DIM)
        s.configure("Head.TLabel", font=("Segoe UI", 13, "bold"), foreground=ACCENT)
        s.configure("TButton", background=PANEL, foreground=FG, padding=(10, 4))
        s.map("TButton", background=[("active", "#334155")])
        s.configure("Treeview", background=PANEL, foreground=FG, fieldbackground=PANEL, rowheight=22)
        s.configure("Treeview.Heading", background="#2f3746", foreground=FG)
        s.map("Treeview", background=[("selected", "#1e40af")])

    def build(self):
        top = ttk.Frame(self.root)
        top.pack(fill="x", padx=10, pady=(8, 4))
        ttk.Label(top, text=APP, style="Head.TLabel").pack(side="left")
        self.total_lbl = ttk.Label(top, text="", style="Dim.TLabel")
        self.total_lbl.pack(side="left", padx=16)
        ttk.Button(top, text="Clean up...", command=self.cleanup).pack(side="right")
        self.days = tk.StringVar(value="14")
        ttk.Entry(top, textvariable=self.days, width=5).pack(side="right", padx=4)
        ttk.Label(top, text="older than (days):").pack(side="right")
        ttk.Button(top, text="Refresh", command=self.refresh).pack(side="right", padx=12)
        # 12-01: BO7 Kronos live view + restore dry run (read only; real restore needs typed RESTORE)
        ttk.Button(top, text="What is live now...", command=self.open_live_view).pack(side="right")

        pw = ttk.PanedWindow(self.root, orient="horizontal")
        pw.pack(fill="both", expand=True, padx=10, pady=4)
        left = ttk.Frame(pw)
        pw.add(left, weight=2)
        self.btree = ttk.Treeview(left, columns=("time", "label", "files", "size", "kind"), show="headings",
                                  selectmode="browse")
        for c, w, t in (("time", 95, "Time"), ("label", 220, "Label"), ("files", 55, "Files"), ("size", 75, "Size"),
                        ("kind", 60, "Type")):
            self.btree.heading(c, text=t)
            self.btree.column(c, width=w, anchor="w" if c == "label" else "center")
        sb = ttk.Scrollbar(left, orient="vertical", command=self.btree.yview)
        self.btree.configure(yscrollcommand=sb.set)
        self.btree.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        self.btree.bind("<<TreeviewSelect>>", lambda e: self.open_backup())
        self.btree.tag_configure("legacy", foreground=DIM)

        right = ttk.Frame(pw)
        pw.add(right, weight=5)
        self.info = ttk.Label(right, text="Pick a backup on the left.", style="Dim.TLabel")
        self.info.pack(fill="x")
        rp = ttk.PanedWindow(right, orient="vertical")
        rp.pack(fill="both", expand=True)
        ff = ttk.Frame(rp)
        rp.add(ff, weight=3)
        self.ftree = ttk.Treeview(ff, columns=("file", "target", "where", "now"), show="headings",
                                  selectmode="extended")
        for c, w, t in (("file", 260, "File in backup"), ("target", 430, "Goes back to"),
                        ("where", 190, "Where from"), ("now", 120, "vs. file now")):
            self.ftree.heading(c, text=t)
            self.ftree.column(c, width=w, anchor="w")
        fsb = ttk.Scrollbar(ff, orient="vertical", command=self.ftree.yview)
        self.ftree.configure(yscrollcommand=fsb.set)
        self.ftree.pack(side="left", fill="both", expand=True)
        fsb.pack(side="left", fill="y")
        self.ftree.bind("<<TreeviewSelect>>", lambda e: self.show_diff())
        self.ftree.tag_configure("guess", foreground=WARN)
        self.ftree.tag_configure("unknown", foreground=BAD)
        self.ftree.tag_configure("note", foreground=DIM)

        df = ttk.Frame(rp)
        rp.add(df, weight=2)
        self.diff = tk.Text(df, bg="#11151c", fg=FG, insertbackground=FG, font=("Consolas", 9), wrap="none",
                            height=12)
        dsb = ttk.Scrollbar(df, orient="vertical", command=self.diff.yview)
        self.diff.configure(yscrollcommand=dsb.set, state="disabled")
        self.diff.pack(side="left", fill="both", expand=True)
        dsb.pack(side="left", fill="y")
        self.diff.tag_configure("add", foreground=GOOD)
        self.diff.tag_configure("del", foreground=BAD)
        self.diff.tag_configure("hunk", foreground=ACCENT)

        bot = ttk.Frame(self.root)
        bot.pack(fill="x", padx=10, pady=(4, 8))
        ttk.Button(bot, text="Restore selected files...", command=lambda: self.restore(False)).pack(side="left")
        ttk.Button(bot, text="Restore to a test folder...", command=lambda: self.restore(True)).pack(side="left",
                                                                                                    padx=6)
        ttk.Button(bot, text="Choose where it goes...", command=self.pick_target).pack(side="left", padx=6)
        ttk.Button(bot, text="Accept the guess", command=self.accept_guess).pack(side="left")
        ttk.Button(bot, text="Select all", command=self.select_all).pack(side="left", padx=6)
        ttk.Button(bot, text="Open backup folder", command=self.open_folder).pack(side="right")
        self.msg = ttk.Label(bot, text="", style="Dim.TLabel")
        self.msg.pack(side="left", padx=12)

    # ---------------------------------------------------------------------------------------- helpers
    def pump(self):
        try:
            while True:
                fn, args = self.q.get_nowait()
                fn(*args)
        except queue.Empty:
            pass
        self.root.after(60, self.pump)

    def bg(self, work, done):
        def run():
            try:
                r = work()
                self.q.put((done, (r, None)))
            except Exception as ex:  # noqa: BLE001 - shown to the user
                self.q.put((done, (None, ex)))
        threading.Thread(target=run, daemon=True).start()

    def open_live_view(self):
        import bo7_live_view
        bo7_live_view.open_window(self.root)

    def say(self, text, colour=DIM):
        self.msg.configure(text=text, foreground=colour)

    # ---------------------------------------------------------------------------------------- backups list
    def refresh(self):
        self.say("reading backups...")
        self.bg(lambda: B.list_backups(), self.got_backups)

    def got_backups(self, res, err):
        if err:
            self.say("could not read backups: %s" % err, BAD)
            return
        self.backups = res
        sel = self.cur["id"] if self.cur else None
        self.btree.delete(*self.btree.get_children())
        for e in res:
            self.btree.insert("", "end", iid=e["id"], tags=(e["kind"],),
                              values=(e["time"].strftime("%m-%d %H:%M"), e["label"], e["count"],
                                      B.human_size(e["size"]), "new" if e["kind"] == "bw" else "old"))
        tot = sum(e["size"] or 0 for e in res)
        self.total_lbl.configure(text="%s   %d backups   total %s" % (B.backup_dir(), len(res), B.human_size(tot)))
        self.say("")
        if sel and self.btree.exists(sel):
            self.btree.selection_set(sel)

    def open_backup(self):
        s = self.btree.selection()
        if not s:
            return
        e = next((b for b in self.backups if b["id"] == s[0]), None)
        if not e:
            return
        self.cur = e
        self.info.configure(text="%s   (%s)   loading files..." % (e["path"], "made by bw_backup" if e["kind"] == "bw"
                                                                    else "old hand-made backup: places are guesses"))
        self.bg(lambda: self.load_rows(e), self.got_rows)

    def load_rows(self, e):
        rows = []
        if e["kind"] == "bw":
            for f in B.bw_files(e["id"]):
                rows.append({"stored": f["stored_path"], "rel": f["stored"], "target": f["target"], "conf": "bw",
                             "guess": False, "note": False, "candidates": [f["target"]],
                             "existed": f.get("existed", True)})
        else:
            for f in B.legacy_files(e["id"]):
                rows.append({"stored": f["stored"], "rel": f["rel"], "target": f["target"],
                             "conf": f["confidence"], "guess": f["guess"], "note": f["note"],
                             "candidates": f["candidates"], "existed": True})
        return e, rows

    def got_rows(self, res, err):
        if err:
            self.say("could not read that backup: %s" % err, BAD)
            return
        e, rows = res
        if not self.cur or e["id"] != self.cur["id"]:
            return
        self.files = rows
        self.ftree.delete(*self.ftree.get_children())
        for i, r in enumerate(rows):
            self.ftree.insert("", "end", iid=str(i), values=self.row_values(r, "..."), tags=self.row_tags(r))
        g = sum(1 for r in rows if r["guess"] and not r["note"])
        self.info.configure(text="%s   %d files%s" % (e["path"], len(rows),
                                                      ("   %d GUESSED places (orange/red): choose or accept before "
                                                       "restoring" % g) if g else ""))
        self.status_gen += 1
        gen = self.status_gen
        threading.Thread(target=self.status_worker, args=(gen, e["id"], rows), daemon=True).start()

    def target_of(self, r):
        return self.picked.get((self.cur["id"], r["stored"])) if self.cur else None

    def row_values(self, r, now):
        t = self.target_of(r)
        if r["note"]:
            return (r["rel"], "(note / manifest - not restored)", "note", "")
        if t:
            return (r["rel"], t, CONF_TEXT["picked"], now)
        tgt = r["target"] or ("? %d places - choose" % len(r["candidates"]) if r["candidates"] else "? choose")
        if not r["existed"]:
            tgt += "   (was NEW at backup time)"
        return (r["rel"], tgt, CONF_TEXT.get(r["conf"], r["conf"]), now)

    def row_tags(self, r):
        if r["note"]:
            return ("note",)
        if self.target_of(r) or not r["guess"]:
            return ()
        return ("guess",) if r["target"] else ("unknown",)

    def status_worker(self, gen, bid, rows):
        for i, r in enumerate(rows):
            if gen != self.status_gen:
                return
            if r["note"]:
                continue
            tgt = self.target_of(r) or r["target"]
            if not r["existed"]:
                st = "created by change"
            elif not tgt:
                st = ""
            else:
                try:
                    st = B.compare(r["stored"], tgt)["status"] if not B.is_text(r["stored"]) else \
                        self.quick_status(r["stored"], tgt)
                except OSError as ex:
                    st = "error: %s" % ex
            self.q.put((self.set_now, (gen, i, st)))

    @staticmethod
    def quick_status(a, b):
        if not os.path.isfile(b):
            return "current missing"
        if os.path.getsize(a) == os.path.getsize(b) and B.sha1(a) == B.sha1(b):
            return "same"
        return "different"

    def set_now(self, gen, i, st):
        if gen != self.status_gen or not self.ftree.exists(str(i)):
            return
        r = self.files[i]
        r["now"] = st
        self.ftree.item(str(i), values=self.row_values(r, st), tags=self.row_tags(r))

    def redraw_rows(self, idxs):
        for i in idxs:
            r = self.files[i]
            self.ftree.item(str(i), values=self.row_values(r, r.get("now", "...")), tags=self.row_tags(r))

    # ---------------------------------------------------------------------------------------- diff
    def show_diff(self):
        s = self.ftree.selection()
        self.diff.configure(state="normal")
        self.diff.delete("1.0", "end")
        if len(s) != 1:
            self.diff.insert("end", "%d files selected." % len(s) if s else "")
            self.diff.configure(state="disabled")
            return
        r = self.files[int(s[0])]
        tgt = self.target_of(r) or r["target"]
        lines = ["backup : %s" % r["stored"], "now    : %s" % (tgt or "(no place chosen yet)")]
        if r["guess"] and not self.target_of(r) and not r["note"]:
            lines.append("place  : %s" % CONF_TEXT.get(r["conf"], r["conf"]))
            if len(r["candidates"]) > 1:
                lines += ["         candidate: %s" % c for c in r["candidates"][:8]]
        body = []
        if r["note"] and B.is_text(r["stored"]):
            body = B._read_text(r["stored"])[:400]
        elif tgt:
            try:
                c = B.compare(r["stored"], tgt)
                lines.append("status : %s" % c["status"])
                body = c["diff"][:4000] or ([] if c["status"] == "same" else
                                            ["(no text diff for this file type)"] if c["status"] == "different" and
                                            not B.is_text(r["stored"]) else [])
                if c["status"] == "different" and B.is_text(r["stored"]) and body:
                    lines.append("diff   : - lines = backup only, + lines = only in the file now")
            except OSError as ex:
                lines.append("error  : %s" % ex)
        for ln in lines:
            self.diff.insert("end", ln + "\n")
        self.diff.insert("end", "\n")
        for ln in body:
            tag = "add" if ln.startswith("+") and not ln.startswith("+++") else \
                "del" if ln.startswith("-") and not ln.startswith("---") else "hunk" if ln.startswith("@@") else ""
            self.diff.insert("end", ln + "\n", tag)
        self.diff.configure(state="disabled")

    # ---------------------------------------------------------------------------------------- choose targets
    def selected_rows(self):
        return [int(i) for i in self.ftree.selection()]

    def select_all(self):
        self.ftree.selection_set(self.ftree.get_children())

    def accept_guess(self):
        idxs = [i for i in self.selected_rows() if self.files[i]["guess"] and not self.files[i]["note"]]
        ok = [i for i in idxs if self.files[i]["target"]]
        if not ok:
            self.say("select orange rows that have a guessed place", WARN)
            return
        for i in ok:
            self.picked[(self.cur["id"], self.files[i]["stored"])] = self.files[i]["target"]
        self.redraw_rows(ok)
        self.say("accepted %d guess(es) - you can restore them now" % len(ok), GOOD)

    def pick_target(self):
        idxs = [i for i in self.selected_rows() if not self.files[i]["note"]]
        if len(idxs) != 1:
            self.say("select ONE file to choose its place", WARN)
            return
        r = self.files[idxs[0]]
        w = tk.Toplevel(self.root)
        w.title("Where does %s go back to?" % os.path.basename(r["stored"]))
        w.configure(bg=BG)
        w.transient(self.root)
        ttk.Label(w, text="Backup file: %s" % r["stored"]).pack(anchor="w", padx=10, pady=(10, 4))
        ttk.Label(w, text="Live files with the same name (best first):", style="Dim.TLabel").pack(anchor="w", padx=10)
        lb = tk.Listbox(w, bg=PANEL, fg=FG, width=110, height=min(12, max(3, len(r["candidates"]))),
                        selectbackground="#1e40af")
        for c in r["candidates"]:
            lb.insert("end", c)
        if r["candidates"]:
            lb.selection_set(0)
        lb.pack(fill="x", padx=10, pady=4)

        def use(path):
            if not path:
                return
            self.picked[(self.cur["id"], r["stored"])] = os.path.normpath(path)
            self.redraw_rows(idxs)
            self.show_diff()
            w.destroy()

        def browse():
            p = filedialog.asksaveasfilename(parent=w, title="Restore to which file?",
                                             initialfile=os.path.basename(r["stored"]),
                                             initialdir=os.path.dirname(r["candidates"][0]) if r["candidates"]
                                             else B.roots().get("mod"), confirmoverwrite=False)
            use(p)

        bf = ttk.Frame(w)
        bf.pack(fill="x", padx=10, pady=10)
        ttk.Button(bf, text="Use selected", command=lambda: use(lb.get(lb.curselection()[0])
                                                                if lb.curselection() else None)).pack(side="left")
        ttk.Button(bf, text="Browse...", command=browse).pack(side="left", padx=6)
        ttk.Button(bf, text="Cancel", command=w.destroy).pack(side="right")

    # ---------------------------------------------------------------------------------------- restore
    def restore(self, to_test):
        if not self.cur:
            return
        idxs = [i for i in self.selected_rows() if not self.files[i]["note"]]
        if not idxs:
            self.say("select the files to restore first (Select all = whole backup)", WARN)
            return
        bw = self.cur["kind"] == "bw"
        pairs, blocked = [], []
        for i in idxs:
            r = self.files[i]
            t = r["target"] if bw else self.target_of(r) or (r["target"] if not r["guess"] else None)
            if not r["existed"]:
                blocked.append("%s (was created by the change - left alone)" % r["rel"])
            elif not t:
                blocked.append("%s (place is a guess - choose or accept it first)" % r["rel"])
            else:
                pairs.append((r, t))
        if not pairs:
            messagebox.showwarning(APP, "Nothing to restore:\n\n" + "\n".join(blocked[:20]), parent=self.root)
            return
        root_map = None
        if to_test:
            d = filedialog.askdirectory(parent=self.root, title="Test folder (files are written under it, live mod "
                                                                "untouched)")
            if not d:
                return
            root_map = {k: os.path.join(d, k) for k in list(B.roots()) + ["other"]}
            pairs = [(r, self.redirect(t, root_map)) for r, t in pairs]
        text = "%s %d file(s) from backup %s%s:\n\n%s%s\n\nThe current versions are backed up first, so this can be " \
               "undone (the undo backup appears at the top of the list)." % (
                   "Write" if to_test else "RESTORE", len(pairs), self.cur["id"],
                   " into the TEST folder" if to_test else " over the LIVE files",
                   "\n".join("  " + t for _, t in pairs[:25]), "\n  ... and %d more" % (len(pairs) - 25)
                   if len(pairs) > 25 else "")
        if blocked:
            text += "\n\nNot restored:\n" + "\n".join("  " + b for b in blocked[:10])
        if not messagebox.askyesno(APP, text, parent=self.root, icon="warning"):
            self.say("cancelled")
            return
        bid = self.cur["id"]
        if bw:
            files = [r["stored"] for r, _ in pairs]
            job = lambda: B.restore(bid, files=files, root_map=root_map)  # noqa: E731
        else:
            files = [{"stored": r["stored"], "target": t} for r, t in pairs]
            job = lambda: B.restore(bid, files=files)  # noqa: E731
        self.say("restoring...")
        self.bg(job, self.restored)

    @staticmethod
    def redirect(target, root_map):
        root, rel = B.split_root(target)
        return B.join_root(root, rel, root_map)

    def restored(self, res, err):
        if err:
            messagebox.showerror(APP, "Restore failed:\n%s" % err, parent=self.root)
            self.say("restore failed", BAD)
            return
        msg = "Restored %d file(s).\nUndo backup: %s" % (len(res["restored"]), res["undo_id"])
        if res["skipped"]:
            msg += "\n\nSkipped:\n" + "\n".join("  %s: %s" % s for s in res["skipped"][:10])
        messagebox.showinfo(APP, msg, parent=self.root)
        self.say("restored %d file(s); undo = %s" % (len(res["restored"]), res["undo_id"]), GOOD)
        self.refresh()

    # ---------------------------------------------------------------------------------------- clean up
    def cleanup(self):
        try:
            days = float(self.days.get())
            if days < 1:
                raise ValueError
        except ValueError:
            self.say("type a number of days (1 or more)", WARN)
            return
        cands = B.cleanup_candidates(days)
        if not cands:
            messagebox.showinfo(APP, "No backups are older than %g days. Nothing to do." % days, parent=self.root)
            return
        size = sum(e["size"] or 0 for e in cands)
        lst = "\n".join("  %s  %s  %s" % (e["time"].strftime("%m-%d %H:%M"), e["id"], B.human_size(e["size"]))
                        for e in cands[:30])
        if len(cands) > 30:
            lst += "\n  ... and %d more" % (len(cands) - 30)
        if not messagebox.askyesno(APP, "DELETE %d backup folder(s) older than %g days (%s)?\n\n%s\n\nThis cannot be "
                                   "undone." % (len(cands), days, B.human_size(size), lst), parent=self.root,
                                   icon="warning", default="no"):
            self.say("clean up cancelled - nothing deleted")
            return
        if not messagebox.askyesno(APP, "Really delete them? Last chance.", parent=self.root, icon="warning",
                                   default="no"):
            self.say("clean up cancelled - nothing deleted")
            return
        r = B.cleanup(days, confirm=True)
        self.say("deleted %d old backup(s)" % len(r["deleted"]), GOOD)
        self.cur = None
        self.refresh()

    def open_folder(self):
        p = self.cur["path"] if self.cur else B.backup_dir()
        if os.path.isdir(p):
            os.startfile(p)


def main():
    root = tk.Tk()
    try:
        ico = os.path.join(HERE, "blackwing_control_panel.ico")
        if os.path.isfile(ico):
            root.iconbitmap(ico)
    except tk.TclError:
        pass
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
