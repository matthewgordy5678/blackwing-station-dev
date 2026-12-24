"""Tests of bw_ui.py, the shared look. The windows open on an invisible Windows desktop, nothing pops up.
Run: py -3.12 -B -X utf8 -m unittest test_bw_ui -v"""
import ctypes
import os
import sys
import tempfile
import tkinter as tk
import unittest
from tkinter import ttk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bw_ui as U  # noqa: E402

REAL_BUTTON, REAL_LABEL = tk.Button, tk.Label


def invisible():
    if os.name != "nt":
        return
    u = ctypes.WinDLL("user32")
    u.CreateDesktopW.restype = ctypes.c_void_p
    u.CreateDesktopW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p]
    u.SetThreadDesktop.argtypes = [ctypes.c_void_p]
    h = u.CreateDesktopW("bw_ui_test", None, None, 0, 0x01FF, None)
    if not h or not u.SetThreadDesktop(h):
        raise unittest.SkipTest("no invisible desktop here")


class Plain(unittest.TestCase):
    def test_colours(self):
        self.assertEqual(U.remap("#1b1f27", "bg"), U.BG)
        self.assertEqual(U.remap("#38bdf8", "fg"), U.GOLD)
        self.assertEqual(U.remap("#123456", "item"), "#123456")            # drawings keep their colours
        for c in (U.BG, U.GOLD, U.GOOD):                                    # new colours are never changed again
            self.assertEqual((U.remap(c, "bg"), U.remap(c, "fg")), (c, c))
        self.assertEqual(U.remap("", "bg"), "")
        self.assertEqual(U.remap("not a colour", "bg"), "not a colour")

    def test_classic_switch(self):
        old = os.environ.pop("BW_UI", None)
        try:
            os.environ["BW_UI"] = "0"
            self.assertFalse(U.install("x"))
            self.assertIs(tk.Button, REAL_BUTTON)
        finally:
            os.environ.pop("BW_UI", None)
            if old is not None:
                os.environ["BW_UI"] = old

    def test_blade_colour_is_remembered(self):
        old = os.environ.get("APPDATA")
        base = "F:/Blackwing_Backups/holding" if os.path.isdir("F:/Blackwing_Backups/holding") else None
        os.environ["APPDATA"] = tempfile.mkdtemp(prefix="bwui_", dir=base)
        try:
            self.assertEqual(U.saber_name(), "blue")
            U.set_saber("green")
            self.assertEqual(U.saber_name(), "green")
            with self.assertRaises(ValueError):
                U.set_saber("brown")
            with open(U.look_file(), "w") as f:
                f.write("{broken")
            self.assertEqual(U.saber_name(), "blue")                        # a damaged file is no error
        finally:
            if old is None:
                os.environ.pop("APPDATA")
            else:
                os.environ["APPDATA"] = old

    def test_shapes_are_pictures(self):
        for p in (U.cut(20, 12, fill="#101010", line="#ffffff"), U.rounded(20, 12, fill="#101010"), U.blade(30, "#2fa8ff")):
            self.assertEqual(p[:8], b"\x89PNG\r\n\x1a\n")


class Windows(unittest.TestCase):
    """an old tool, written with plain tkinter, must keep working after install()"""

    @classmethod
    def setUpClass(cls):
        invisible()
        os.environ.pop("BW_UI", None)
        assert U.install("test") and U.install("test")
        cls.r = tk.Tk()
        cls.r.report_callback_exception = lambda *a: cls.bad.append(a)
        cls.bad = []

    @classmethod
    def tearDownClass(cls):
        cls.r.destroy()
        assert not cls.bad, cls.bad

    def test_button_behaves_like_the_old_one(self):
        hits, v = [], tk.StringVar(value="A")
        b = tk.Button(self.r, text="Go", bg="#0e7490", fg="white", font=("Segoe UI", 11, "bold"), padx=20, relief="flat",
                      command=lambda: hits.append(1), activebackground="#0891b2", bd=0, cursor="hand2")
        b.pack()
        b.invoke()
        self.assertEqual(hits, [1])
        b.config(state="disabled")
        b.invoke()
        self.assertEqual(hits, [1])
        b["state"] = "normal"
        b["text"] = "Again"
        self.assertEqual((b["text"], b.cget("bg"), str(b["state"])), ("Again", "#0e7490", "normal"))
        b.configure(textvariable=v, bg="#15803d")
        b.configure(relief="sunken")
        self.assertIn("text", b.keys())
        self.assertIsInstance(b.configure(), dict)
        b.flash()
        self.assertIsInstance(b, tk.Widget)

    def test_parts_make_and_change(self):
        f = tk.Frame(self.r, bg="#1b1f27")
        f.pack()
        self.assertEqual(f["bg"], U.BG)
        lab = tk.Label(f, text="hello", bg="#1b1f27", fg="#e8edf5")
        lab.pack()
        lab.config(fg="#9aa5b8")
        self.assertEqual(lab.cget("fg"), U.DIM)
        c = tk.Canvas(f, width=50, height=40, bg="#14161c")
        i = c.create_rectangle(1, 1, 9, 9, fill="#ab12cd")
        self.assertEqual(c.itemcget(i, "fill"), "#ab12cd")
        n = tk.IntVar(value=0)
        k = tk.Checkbutton(f, text="tick", variable=n, bg="#1b1f27", fg="white", selectcolor="#2a303b")
        k.pack()
        k.invoke()
        self.assertEqual(n.get(), 1)
        lb = tk.Listbox(f)
        s = tk.Scrollbar(f, command=lb.yview)
        lb.config(yscrollcommand=s.set)
        lb.insert("end", *range(50))
        lb.see(49)
        for w in (tk.Entry(f), tk.Text(f, height=2), ttk.Combobox(f, values=["a"]), ttk.Treeview(f), ttk.Progressbar(f), tk.Scale(f)):
            w.pack()
        self.r.update()

    def test_tab_rows(self):
        f = tk.Frame(self.r, width=360, height=200)
        f.pack_propagate(False)
        f.pack()
        nb = ttk.Notebook(f)
        for n in range(9):
            nb.add(tk.Frame(nb), text="Long tab name %d" % n)
        row = U.TabRow(f, nb)
        row.pack(fill="x")
        nb.pack(fill="both", expand=True)
        self.r.deiconify()
        self.r.update()
        row._bw_draw()
        self.assertEqual(len(row.at), 9)
        self.assertGreater(len({y for _, _, y, _ in row.at}), 1)            # more than one row
        self.assertTrue(all(x + w <= row.winfo_width() + 4 for _, x, _, w in row.at if x))
        t, x, y, w = row.at[7]
        e = type("E", (), dict(x=x + 5, y=y + 5))()
        self.assertEqual(row._find(e), t)
        nb.hide(3)
        row._bw_draw()
        self.assertEqual(len(row.at), 8)

    def test_squeezed_tabs_become_rows_and_cut_buttons_are_found(self):
        f = tk.Frame(self.r, width=300, height=120)
        f.pack_propagate(False)
        f.pack()
        nb = ttk.Notebook(f)
        nb.pack(fill="both", expand=True)
        for n in range(8):
            nb.add(tk.Frame(nb), text="Tab number %d" % n)
        self.r.deiconify()
        self.r.update()
        U._tab_rows(self.r)
        self.r.update()
        rows = [w for w in f.winfo_children() if isinstance(w, U.TabRow)]
        self.assertEqual(len(rows), 1)
        nb.event_generate("<Configure>")
        self.r.update()
        self.assertEqual(len([w for w in f.winfo_children() if isinstance(w, U.TabRow)]), 1)
        w = tk.Toplevel(self.r)
        w.geometry("200x60")
        box = tk.Frame(w, height=20)
        box.pack_propagate(False)
        box.pack(fill="x")
        tk.Button(box, text="A button that is far too wide for this window").pack(side="left")
        self.r.update()
        dx, dy = U.cut_off(w)
        self.assertTrue(dx > 20 and dy > 3, (dx, dy))
        w.destroy()

    def test_window_and_menu(self):
        w = tk.Toplevel(self.r)
        m = tk.Menu(w)
        sub = tk.Menu(m, tearoff=0)
        sub.add_command(label="Open", command=lambda: None)
        m.add_cascade(label="File", menu=sub)
        w.config(menu=m)
        w.title("Test")
        self.r.update()
        U.dark_title(w)
        w.destroy()
        self.r.update()

    def test_cards_work_with_the_keyboard(self):
        hits = []
        top = tk.Toplevel(self.r)
        top.geometry("760x420")
        r = U.Rack(top, "Guns", "", lambda k, b: hits.append((k, b)))
        r.pack(fill="both", expand=True)
        r.set_sections([{"title": "A", "cards": [{"key": "g%d" % i, "name": "Gun", "buttons": [{"id": "view", "text": "View"}, {"id": "no", "text": "Off", "on": False},
                                                                                                  {"id": "put", "text": "Install", "kind": "primary"}]} for i in range(12)]}])
        self.r.update()
        r._bw_draw()
        self.assertEqual(str(r.cv.cget("takefocus")), "1")
        r._next(0)
        self.assertEqual(r.hot, "b:g0:view")
        r._press(None)
        r._next(1)                      # the button that is off is left out
        r._press(None)
        self.assertEqual(hits, [("g0", "view"), ("g0", "put")])
        for _ in range(22):
            r._next(1)
        self.assertEqual(r.hot, "b:g11:put")
        a, b = r.pos["g11"]
        self.assertGreaterEqual(a + 1, r.cv.canvasy(0))
        self.assertLessEqual(b - 1, r.cv.canvasy(0) + r.cv.winfo_height())
        r._next(1)
        self.assertEqual(r.hot, "b:g0:view")
        top.destroy()



if __name__ == "__main__":
    unittest.main()
