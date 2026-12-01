r"""minimap_preview.py - what the F10 MINIMAP v2 will show for a Map Maker project, before building (12-01).

It does not draw anything itself: it calls tools\minimap_build.py (build_sheets, room_names, nav_states, draw_sheet,
make_legend - the same v2 drawing the build uses: room names, no-navmesh rooms hatched, doors + prices, machines,
pads, spawns) into a scratch folder and lays the sheets out on one picture with the legend.

API
  render(project, path=None, nav=True, out_dir=None)  -> {"png", "sheets": [{"n", "png", "px", "levels", "rooms"}],
                                                          "legend", "nonav", "map"}
  open_preview(parent, project, nav=True)               -> Tk Toplevel viewer (sheet list, prev/next, save PNG)
  py -3.12 minimap_preview.py <project.json|map key> [--out PNG] [--no-nav] [--show]
"""
import argparse
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import minimap_build as MB  # noqa: E402

BG = (14, 17, 26)


def _load(project):
    if isinstance(project, dict):
        return project, None
    p = project
    if not os.path.isfile(p):
        p = os.path.join(MB.MAPS_DIR, project + ".json")
    import json
    with open(p, encoding="utf-8") as f:
        return json.load(f), p


def render(project, path=None, nav=True, out_dir=None, log=None):
    """minimap v2 sheets of a project -> one overview PNG (path, default <out_dir>/<map>_minimap_preview.png)"""
    from PIL import Image, ImageDraw
    proj, _src = _load(project)
    key = proj.get("map", "project")
    out_dir = out_dir or tempfile.mkdtemp(prefix="bw_mm_prev_")
    os.makedirs(out_dir, exist_ok=True)
    quiet = log or (lambda *_a: None)
    sheets = MB.build_sheets(proj)
    names = MB.room_names(proj)
    st = MB.nav_states(proj, quiet) if nav else None
    nonav = set(i for i, s in enumerate(st or []) if s == "none")
    extra = {"names": names, "nonav": nonav}
    rows = []
    for sh in sheets:
        p = os.path.join(out_dir, MB.image_name(key, sh["n"]) + ".png")
        MB.draw_sheet(proj, sh, p, extra)
        rows.append({"n": sh["n"], "png": p, "px": sh["px"], "levels": sh["levels"], "rooms": len(sh["rooms"]),
                     "ext": round(sh["ext"], 1)})
    MB.make_legend(out_dir)
    legend = os.path.join(out_dir, "bw_mm_legend.png")
    # overview: sheets at 512 px in up to 3 columns, title on top, legend below
    T = 512
    cols = min(3, max(1, len(rows)))
    nrow = max(1, (len(rows) + cols - 1) // cols)
    W, H = cols * (T + 8) + 8, 40 + nrow * (T + 28) + 72
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    f, fb = MB._font(13), MB._font(16)
    title = proj.get("title", key).replace(" (per-level host fit)", "")
    d.text((10, 10), "MINIMAP v2 preview  %s  on %s  -  %d sheet(s), %d rooms%s" % (
        title[:60], proj.get("bo7map", "?"), len(rows), len(proj.get("rooms", [])),
        "" if st is not None or not nav else "  (no navmesh data: no hatching)"), font=fb, fill=(235, 240, 250))
    for i, r in enumerate(rows):
        x, y = 8 + (i % cols) * (T + 8), 40 + (i // cols) * (T + 28)
        im = Image.open(r["png"]).convert("RGBA")
        if im.size[0] != T:
            im = im.resize((T, T), Image.LANCZOS)
        img.paste(im, (x, y + 20), im)
        lv = ",".join(str(v) for v in r["levels"][:8]) + ("..." if len(r["levels"]) > 8 else "")
        d.text((x + 2, y + 2), "sheet %d  %dpx  %d rooms  L%s%s" % (r["n"], r["px"], r["rooms"], lv,
                                                                   "  (start)" if r["n"] == 1 else ""),
               font=f, fill=(200, 210, 225))
    lg = Image.open(legend).convert("RGBA")
    img.paste(lg, (8, H - 68), lg)
    path = path or os.path.join(out_dir, key + "_minimap_preview.png")
    img.save(path, optimize=True)
    return {"png": path, "sheets": rows, "legend": legend, "nonav": len(nonav), "nav": st is not None, "map": key,
            "dir": out_dir}


def open_preview(parent, project, nav=True):
    """Tk viewer: sheet list on the left, the sheet (or the overview) on the right, prev / next, save PNG"""
    import tkinter as tk
    from tkinter import filedialog, ttk
    from PIL import Image, ImageTk
    res = render(project, nav=nav)
    top = tk.Toplevel(parent)
    top.title("Minimap preview - %s" % res["map"])
    top.configure(bg="#0e111a")
    left = tk.Frame(top, bg="#0e111a")
    left.pack(side="left", fill="y", padx=6, pady=6)
    lb = tk.Listbox(left, width=34, height=18, bg="#161b28", fg="#e6ebf5", selectbackground="#34507e",
                    activestyle="none", exportselection=False)
    lb.pack(fill="y", expand=True)
    items = [("Overview (all sheets)", res["png"])] + [
        ("Sheet %d - %d rooms, L%s" % (r["n"], r["rooms"], ",".join(map(str, r["levels"][:6]))), r["png"])
        for r in res["sheets"]]
    for t, _p in items:
        lb.insert("end", t)
    info = tk.Label(left, bg="#0e111a", fg="#aab4c8", justify="left", anchor="w",
                    text="%d sheet(s); %s" % (len(res["sheets"]), "%d room(s) hatched: no zombie path" % res["nonav"]
                                              if res["nav"] else "no navmesh data"))
    info.pack(fill="x", pady=4)
    bar = tk.Frame(left, bg="#0e111a")
    bar.pack(fill="x")
    canvas = tk.Label(top, bg="#0e111a")
    canvas.pack(side="left", fill="both", expand=True, padx=6, pady=6)
    lg = ImageTk.PhotoImage(Image.open(res["legend"]))
    tk.Label(left, image=lg, bg="#0e111a").pack(pady=4)
    state = {"i": 0, "img": None, "lg": lg}

    def show(i):
        i = max(0, min(len(items) - 1, i))
        state["i"] = i
        lb.selection_clear(0, "end")
        lb.selection_set(i)
        im = Image.open(items[i][1])
        mx = (min(1100, top.winfo_screenwidth() - 380), min(820, top.winfo_screenheight() - 120))
        im.thumbnail(mx, Image.LANCZOS)
        state["img"] = ImageTk.PhotoImage(im)
        canvas.configure(image=state["img"])

    def save():
        p = filedialog.asksaveasfilename(parent=top, defaultextension=".png", initialfile=os.path.basename(items[state["i"]][1]),
                                         filetypes=[("PNG", "*.png")])
        if p:
            shutil.copyfile(items[state["i"]][1], p)

    ttk.Button(bar, text="< Prev", command=lambda: show(state["i"] - 1)).pack(side="left")
    ttk.Button(bar, text="Next >", command=lambda: show(state["i"] + 1)).pack(side="left", padx=4)
    ttk.Button(bar, text="Save PNG...", command=save).pack(side="right")
    lb.bind("<<ListboxSelect>>", lambda _e: lb.curselection() and show(lb.curselection()[0]))
    top.bind("<Left>", lambda _e: show(state["i"] - 1))
    top.bind("<Right>", lambda _e: show(state["i"] + 1))

    def closed():
        shutil.rmtree(res["dir"], ignore_errors=True)
        top.destroy()
    top.protocol("WM_DELETE_WINDOW", closed)
    show(0)
    return top


def main(argv=None):
    ap = argparse.ArgumentParser(description="preview the F10 minimap v2 of a Map Maker project")
    ap.add_argument("project")
    ap.add_argument("--out")
    ap.add_argument("--no-nav", action="store_true")
    ap.add_argument("--show", action="store_true", help="open the Tk viewer")
    o = ap.parse_args(argv)
    if o.show:
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
        w = open_preview(root, o.project, nav=not o.no_nav)
        w.bind("<Destroy>", lambda e: e.widget is w and root.destroy())
        root.mainloop()
        return 0
    r = render(o.project, o.out, nav=not o.no_nav, log=print)
    print("%s: %d sheet(s), %d no-nav room(s) -> %s" % (r["map"], len(r["sheets"]), r["nonav"], r["png"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
