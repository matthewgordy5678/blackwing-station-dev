"""Blackwing FX & Lighting Maker - Tk window (stdlib + Tk only).

A self-contained window over tools_src/tools/map_mood.py. It lets the user
pick mood presets, set effects per spot, place lamps, pick an ambience
sound, and preview the result as a text summary + canvas diagram.

  python3 fx_lighting_maker.pyw            (or double-click on Windows)

RULES THIS WINDOW FOLLOWS (see fx_plan.py for the grounding):
  * The only GSC it ever shows comes from map_mood.gsc_for() - imported
    from the user's tools dir, never duplicated here. If map_mood.py cannot
    be found, the mood / GSC parts refuse to run and say so.
  * Spots, lamps and ambience are PLAN-ONLY: no repo apply path exists for
    them at HEAD b4b3578, so the window stores them in the plan JSON and
    draws them in the preview, but never emits GSC for them.
  * Preview is a rendered summary / diagram. It NEVER launches the game.
  * Offline only. No network, no subprocess, no game files are read.
"""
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
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fx_plan  # noqa: E402  (headless core: plan model, validation, preview)

TITLE = "Blackwing FX & Lighting Maker"
UNPROVEN_BANNER = ("PLAN ONLY: this section is stored in the plan and drawn in the "
                   "preview, but this maker emits no GSC for it and nothing is "
                   "installed in-game. (The proven per-room fx/sound path is "
                   "map_mood.py preset 'amb' in data\\map_moods.json.)")

# 12-01 merge (main PC): the workbench layout is tools\ + data\, so the window finds the real
# map_mood.py next to itself and the real data\map_moods.json without browsing.
WORKBENCH = os.path.dirname(HERE)
REAL_DATA = os.path.join(WORKBENCH, "data", "map_moods.json")
PLANS_DIR = os.path.join(WORKBENCH, "data", "fx_plans")
SAMPLE_DATA = os.path.join(PLANS_DIR, "map_moods_sample.json")
TOOL_ID = "fx_lighting_maker"


def target_labels():
    """Target combo values from data\\game_targets.json (tools\\game_targets.py); BO7 / BO3 when it is missing."""
    try:
        import game_targets as GT
        return tuple(GT.labels_for(TOOL_ID)) or ("BO7",), GT.initial_target(TOOL_ID)
    except Exception:  # noqa: BLE001 - the window must open without the shared target list
        return ("BO7", "BO3"), "BO7"


class Maker(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(TITLE)
        self.geometry("1100x720")
        self.mood_mod = None
        self.mood_path = ""
        self.data = None
        self.data_path = ""
        self.plan = fx_plan.new_plan()
        self.plan_path = ""
        self._build()
        mod, path = fx_plan.find_mood_module([HERE])
        if mod is not None:
            self.mood_mod, self.mood_path = mod, path
            self.mood_entry.insert(0, path)
        if os.path.isfile(REAL_DATA):
            self.data_path = REAL_DATA
            self._reload_data()
        else:
            self._load_sample_data()
        self._refresh_all()

    # ------------------------------------------------------------------ UI build
    def _build(self):
        top = ttk.Frame(self, padding=6)
        top.pack(fill="x")
        ttk.Label(top, text="map_mood.py:").pack(side="left")
        self.mood_entry = ttk.Entry(top, width=46)
        self.mood_entry.pack(side="left", padx=4)
        ttk.Button(top, text="Browse tools dir...", command=self._browse_tools).pack(side="left")
        ttk.Label(top, text="Mood data:").pack(side="left", padx=(10, 0))
        self.data_entry = ttk.Entry(top, width=34)
        self.data_entry.pack(side="left", padx=4)
        ttk.Button(top, text="Browse...", command=self._browse_data).pack(side="left")
        ttk.Button(top, text="Sample data", command=self._load_sample_data).pack(side="left", padx=4)
        labels, first = target_labels()
        ttk.Label(top, text="Target:").pack(side="left", padx=(10, 0))
        self.target = tk.StringVar(value=first if first in labels else labels[0])
        ttk.Combobox(top, textvariable=self.target, values=list(labels), width=6,
                     state="readonly").pack(side="left", padx=4)

        self.status = ttk.Label(self, text="", anchor="w", padding=(6, 2))
        self.status.pack(fill="x")

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=6, pady=4)
        self.nb = nb
        self._build_mood_tab(nb)
        self._build_spots_tab(nb)
        self._build_lamps_tab(nb)
        self._build_ambience_tab(nb)
        self._build_preview_tab(nb)

        bot = ttk.Frame(self, padding=6)
        bot.pack(fill="x")
        ttk.Button(bot, text="Validate plan", command=self._on_validate).pack(side="left")
        ttk.Button(bot, text="Save plan...", command=self._on_save_plan).pack(side="left", padx=4)
        ttk.Button(bot, text="Load plan...", command=self._on_load_plan).pack(side="left")
        ttk.Button(bot, text="Export mood GSC...", command=self._on_export_gsc).pack(side="left", padx=4)
        ttk.Button(bot, text="Refresh preview", command=self._refresh_preview).pack(side="left")
        ttk.Label(bot, text="Preview never launches the game.",
                  foreground="gray").pack(side="right")

    def _build_mood_tab(self, nb):
        tab = ttk.Frame(nb, padding=6)
        nb.add(tab, text="Mood preset")
        left = ttk.Frame(tab)
        left.pack(side="left", fill="y")
        ttk.Label(left, text="Map key:").pack(anchor="w")
        self.mapkey_entry = ttk.Entry(left, width=28)
        self.mapkey_entry.pack(anchor="w", pady=(0, 6))
        self.mapkey_entry.insert(0, "imp_example")
        ttk.Label(left, text="Preset (from mood data):").pack(anchor="w")
        self.preset_list = tk.Listbox(left, width=32, height=14, exportselection=False)
        self.preset_list.pack(fill="y")
        self.preset_list.bind("<<ListboxSelect>>", lambda _e: self._on_preset_pick())
        right = ttk.Frame(tab)
        right.pack(side="left", fill="both", expand=True, padx=(8, 0))
        ttk.Label(right, text="Preset detail (fields map_mood.py proves):").pack(anchor="w")
        self.preset_detail = tk.Text(right, width=60, height=18, wrap="word",
                                     state="disabled")
        self.preset_detail.pack(fill="both", expand=True)
        ttk.Label(right, text="Only bank / vision / sun / sundir / pfx are emitted. "
                  "Wish keys are shown but never emitted.", wraplength=480,
                  foreground="gray").pack(anchor="w", pady=(4, 0))

    def _build_spots_tab(self, nb):
        tab = ttk.Frame(nb, padding=6)
        nb.add(tab, text="Effects per spot")
        ttk.Label(tab, text=UNPROVEN_BANNER, wraplength=960,
                  foreground="#8a5a00").pack(anchor="w", pady=(0, 6))
        ttk.Label(tab, text="Coordinates are plan units (sketch grid) - "
                  "no repo mapping to game units exists.").pack(anchor="w")
        self.spot_list = tk.Listbox(tab, width=110, height=8, exportselection=False)
        self.spot_list.pack(fill="x", pady=6)
        self.spot_list.bind("<<ListboxSelect>>", lambda _e: self._fill_spot_form())
        form = ttk.Frame(tab)
        form.pack(fill="x")
        self.spot_id = self._field(form, "ID:", 0, 0)
        self.spot_x = self._field(form, "X:", 0, 2)
        self.spot_y = self._field(form, "Y:", 0, 4)
        self.spot_effect = ttk.Combobox(form, values=list(fx_plan.SPOT_EFFECT_CHOICES),
                                        width=14)
        ttk.Label(form, text="Effect:").grid(row=1, column=0, sticky="w")
        self.spot_effect.grid(row=1, column=1, sticky="w", padx=2)
        self.spot_effect.set("fog")
        self.spot_int = self._field(form, "Intensity 0..1:", 1, 2)
        btns = ttk.Frame(tab)
        btns.pack(fill="x", pady=6)
        ttk.Button(btns, text="Add / update spot", command=self._on_spot_add).pack(side="left")
        ttk.Button(btns, text="Remove selected", command=self._on_spot_del).pack(side="left", padx=4)

    def _build_lamps_tab(self, nb):
        tab = ttk.Frame(nb, padding=6)
        nb.add(tab, text="Lamps")
        ttk.Label(tab, text=UNPROVEN_BANNER, wraplength=960,
                  foreground="#8a5a00").pack(anchor="w", pady=(0, 6))
        self.lamp_list = tk.Listbox(tab, width=110, height=8, exportselection=False)
        self.lamp_list.pack(fill="x", pady=6)
        self.lamp_list.bind("<<ListboxSelect>>", lambda _e: self._fill_lamp_form())
        form = ttk.Frame(tab)
        form.pack(fill="x")
        self.lamp_id = self._field(form, "ID:", 0, 0)
        self.lamp_x = self._field(form, "X:", 0, 2)
        self.lamp_y = self._field(form, "Y:", 0, 4)
        self.lamp_r = self._field(form, "Colour R 0..1:", 1, 0)
        self.lamp_g = self._field(form, "Colour G 0..1:", 1, 2)
        self.lamp_b = self._field(form, "Colour B 0..1:", 1, 4)
        self.lamp_radius = self._field(form, "Radius > 0:", 2, 0)
        btns = ttk.Frame(tab)
        btns.pack(fill="x", pady=6)
        ttk.Button(btns, text="Add / update lamp", command=self._on_lamp_add).pack(side="left")
        ttk.Button(btns, text="Remove selected", command=self._on_lamp_del).pack(side="left", padx=4)

    def _build_ambience_tab(self, nb):
        tab = ttk.Frame(nb, padding=6)
        nb.add(tab, text="Ambience sound")
        ttk.Label(tab, text=UNPROVEN_BANNER, wraplength=960,
                  foreground="#8a5a00").pack(anchor="w", pady=(0, 6))
        ttk.Label(tab, text="Sound name is a plan label only. Kronos sound memory is "
                  "reported nearly full (~2 s free), so even a future emitter "
                  "may not fit a new ambience loop.", wraplength=960).pack(anchor="w")
        form = ttk.Frame(tab)
        form.pack(fill="x", pady=10)
        self.amb_sound = self._field(form, "Sound name:", 0, 0)
        self.amb_vol = self._field(form, "Volume 0..1:", 0, 2)
        self.amb_vol.insert(0, "0.8")
        ttk.Button(form, text="Set ambience", command=self._on_amb_set).grid(
            row=0, column=4, padx=8)
        ttk.Button(form, text="Clear", command=self._on_amb_clear).grid(row=0, column=5)
        self.amb_status = ttk.Label(tab, text="Ambience: (none)", anchor="w")
        self.amb_status.pack(anchor="w", pady=6)

    def _build_preview_tab(self, nb):
        tab = ttk.Frame(nb, padding=6)
        nb.add(tab, text="Preview")
        ttk.Label(tab, text="Rendered summary + diagram of the mood application. "
                  "This is a preview only - it never launches the game.",
                  wraplength=960).pack(anchor="w", pady=(0, 4))
        mid = ttk.Frame(tab)
        mid.pack(fill="both", expand=True)
        self.preview_text = tk.Text(mid, width=62, height=22, wrap="word",
                                    state="disabled")
        self.preview_text.pack(side="left", fill="both", expand=True)
        self.canvas = tk.Canvas(mid, width=380, height=340, background="white",
                                highlightthickness=1, highlightbackground="gray")
        self.canvas.pack(side="left", fill="y", padx=(6, 0))
        self.preview_warn = ttk.Label(tab, text="", anchor="w", wraplength=960,
                                      foreground="#8a5a00")
        self.preview_warn.pack(fill="x", pady=(4, 0))

    def _field(self, parent, label, row, col):
        ttk.Label(parent, text=label).grid(row=row, column=col, sticky="w")
        ent = ttk.Entry(parent, width=14)
        ent.grid(row=row, column=col + 1, sticky="w", padx=2, pady=2)
        return ent

    # ------------------------------------------------------------------ data loading
    def _set_status(self, msg):
        self.status.config(text=msg)

    def _load_sample_data(self):
        path = SAMPLE_DATA if os.path.isfile(SAMPLE_DATA) else os.path.join(HERE, "map_moods_sample.json")
        try:
            self.data = fx_plan.load_data(path, self.mood_mod)
            self.data_path = path
            self.data_entry.delete(0, "end")
            self.data_entry.insert(0, path)
            self._set_status("Sample mood data loaded (SAMPLE - not repo data). "
                             "Load your own data/map_moods.json to use real presets.")
        except Exception as e:  # noqa: BLE001
            self.data = None
            self._set_status("Sample data failed to load: %s" % e)

    def _browse_tools(self):
        d = filedialog.askdirectory(title="Pick the tools dir holding map_mood.py")
        if not d:
            return
        mod, path = fx_plan.find_mood_module([d])
        if mod is None:
            messagebox.showerror(TITLE, "No usable map_mood.py found under:\n%s" % d)
            return
        self.mood_mod, self.mood_path = mod, path
        self.mood_entry.delete(0, "end")
        self.mood_entry.insert(0, path)
        self._set_status("map_mood.py loaded from %s" % path)
        if self.data_path:
            self._reload_data()
        self._refresh_all()

    def _browse_data(self):
        path = filedialog.askopenfilename(title="Pick map_moods.json",
                                          filetypes=[("JSON", "*.json")])
        if path:
            self.data_path = path
            self._reload_data()
            self._refresh_all()

    def _reload_data(self):
        try:
            self.data = fx_plan.load_data(self.data_path, self.mood_mod)
            self.data_entry.delete(0, "end")
            self.data_entry.insert(0, self.data_path)
            self._set_status("Mood data loaded from %s" % self.data_path)
        except Exception as e:  # noqa: BLE001
            self.data = None
            self._set_status("Mood data failed to load: %s" % e)

    # ------------------------------------------------------------------ sync <-> plan
    def _sync_plan_from_ui(self):
        self.plan["map_key"] = self.mapkey_entry.get().strip()
        sel = self.preset_list.curselection()
        if sel:
            self.plan["preset"] = self.preset_list.get(sel[0])
        self.plan["ambience"] = {
            "sound": self.amb_sound.get().strip(),
            "volume": self._float(self.amb_vol.get(), 0.8),
        }

    def _refresh_all(self):
        self._refresh_presets()
        self._refresh_spots()
        self._refresh_lamps()
        self._refresh_ambience()
        self._refresh_preview()

    def _refresh_presets(self):
        self.preset_list.delete(0, "end")
        if not self.data:
            return
        for name in sorted((self.data.get("presets") or {})):
            self.preset_list.insert("end", name)
        cur = self.plan.get("preset", "")
        if not cur and self.data:
            # Auto-pick the preset the data maps this map key to (longest
            # prefix match, mirroring map_mood.preset_for_map).
            key = self.mapkey_entry.get().strip().lower()
            best = ""
            for pfx, name in (self.data.get("maps") or {}).items():
                if not pfx.startswith("_") and key.startswith(pfx.lower()) \
                        and len(pfx) > len(best):
                    best, cur = pfx, name
            self.plan["preset"] = cur
        for i, name in enumerate(sorted((self.data.get("presets") or {}))):
            if name == cur:
                self.preset_list.selection_set(i)
                break
        self._on_preset_pick()

    def _on_preset_pick(self):
        sel = self.preset_list.curselection()
        self.preset_detail.config(state="normal")
        self.preset_detail.delete("1.0", "end")
        if not sel or not self.data:
            self.preset_detail.insert("end", "(no preset selected)")
        else:
            name = self.preset_list.get(sel[0])
            preset = (self.data.get("presets") or {}).get(name, {})
            self.plan["preset"] = name
            lines = ["Preset: %s" % name,
                     "Title: %s" % preset.get("title", "-")]
            for k in fx_plan.EMITTED_KEYS:
                if k in preset:
                    lines.append("%s: %s  [EMITTED by map_mood.py]" % (k, preset[k]))
                    st = preset.get(k + "_status")
                    if st:
                        lines.append("    status: %s" % st)
            for k in (preset.get("wish") or {}):
                lines.append("wish %s: %s  [NOT EMITTED]" % (k, preset["wish"][k]))
            if self.mood_mod is not None:
                try:
                    lines.append("")
                    lines.append("usings: %s" % ", ".join(
                        self.mood_mod.gsc_usings(name, self.data)))
                except Exception as e:  # noqa: BLE001
                    lines.append("usings: (error: %s)" % e)
            else:
                lines.append("")
                lines.append("map_mood.py not loaded: usings / GSC unavailable.")
            self.preset_detail.insert("end", "\n".join(lines))
        self.preset_detail.config(state="disabled")

    # ------------------------------------------------------------------ spots
    def _refresh_spots(self):
        self.spot_list.delete(0, "end")
        for s in self.plan.get("spots", []):
            self.spot_list.insert(
                "end", "%s  effect=%s intensity=%s  at (%s, %s)  [plan only]"
                % (s.get("id"), s.get("effect"), s.get("intensity"),
                   s.get("x"), s.get("y")))

    def _fill_spot_form(self):
        sel = self.spot_list.curselection()
        if not sel:
            return
        s = self.plan["spots"][sel[0]]
        for ent, val in ((self.spot_id, s.get("id", "")),
                         (self.spot_x, s.get("x", "")),
                         (self.spot_y, s.get("y", "")),
                         (self.spot_int, s.get("intensity", ""))):
            ent.delete(0, "end")
            ent.insert(0, str(val))
        self.spot_effect.set(str(s.get("effect", "fog")))

    def _on_spot_add(self):
        sid = self.spot_id.get().strip()
        try:
            x = float(self.spot_x.get())
            y = float(self.spot_y.get())
            inten = float(self.spot_int.get())
        except ValueError:
            messagebox.showerror(TITLE, "X, Y and intensity must be numbers.")
            return
        if not sid:
            messagebox.showerror(TITLE, "Spot ID is empty.")
            return
        if not 0 <= inten <= 1:
            messagebox.showerror(TITLE, "Intensity must be 0..1.")
            return
        row = {"id": sid, "x": x, "y": y,
               "effect": self.spot_effect.get().strip() or "fog",
               "intensity": inten}
        spots = self.plan.setdefault("spots", [])
        for i, s in enumerate(spots):
            if s.get("id") == sid:
                spots[i] = row
                break
        else:
            spots.append(row)
        self._refresh_spots()
        self._refresh_preview()

    def _on_spot_del(self):
        sel = self.spot_list.curselection()
        if sel:
            del self.plan["spots"][sel[0]]
            self._refresh_spots()
            self._refresh_preview()

    # ------------------------------------------------------------------ lamps
    def _refresh_lamps(self):
        self.lamp_list.delete(0, "end")
        for lm in self.plan.get("lamps", []):
            self.lamp_list.insert(
                "end", "%s  color=%s radius=%s  at (%s, %s)  [plan only]"
                % (lm.get("id"), lm.get("color"), lm.get("radius"),
                   lm.get("x"), lm.get("y")))

    def _fill_lamp_form(self):
        sel = self.lamp_list.curselection()
        if not sel:
            return
        lm = self.plan["lamps"][sel[0]]
        c = lm.get("color") or [1.0, 1.0, 1.0]
        for ent, val in ((self.lamp_id, lm.get("id", "")),
                         (self.lamp_x, lm.get("x", "")),
                         (self.lamp_y, lm.get("y", "")),
                         (self.lamp_r, c[0]), (self.lamp_g, c[1]),
                         (self.lamp_b, c[2]),
                         (self.lamp_radius, lm.get("radius", ""))):
            ent.delete(0, "end")
            ent.insert(0, str(val))

    def _on_lamp_add(self):
        lid = self.lamp_id.get().strip()
        try:
            x = float(self.lamp_x.get())
            y = float(self.lamp_y.get())
            r = float(self.lamp_r.get())
            g = float(self.lamp_g.get())
            b = float(self.lamp_b.get())
            radius = float(self.lamp_radius.get())
        except ValueError:
            messagebox.showerror(TITLE, "X, Y, colour and radius must be numbers.")
            return
        if not lid:
            messagebox.showerror(TITLE, "Lamp ID is empty.")
            return
        if not all(0 <= v <= 1 for v in (r, g, b)):
            messagebox.showerror(TITLE, "Colour channels must be 0..1.")
            return
        if radius <= 0:
            messagebox.showerror(TITLE, "Radius must be > 0.")
            return
        row = {"id": lid, "x": x, "y": y, "color": [r, g, b], "radius": radius}
        lamps = self.plan.setdefault("lamps", [])
        for i, lm in enumerate(lamps):
            if lm.get("id") == lid:
                lamps[i] = row
                break
        else:
            lamps.append(row)
        self._refresh_lamps()
        self._refresh_preview()

    def _on_lamp_del(self):
        sel = self.lamp_list.curselection()
        if sel:
            del self.plan["lamps"][sel[0]]
            self._refresh_lamps()
            self._refresh_preview()

    # ------------------------------------------------------------------ ambience
    def _refresh_ambience(self):
        amb = self.plan.get("ambience") or {}
        self.amb_sound.delete(0, "end")
        self.amb_sound.insert(0, str(amb.get("sound", "")))
        self.amb_vol.delete(0, "end")
        self.amb_vol.insert(0, str(amb.get("volume", 0.8)))
        self.amb_status.config(
            text="Ambience: %s" % (amb.get("sound") or "(none)")
            + ("  (volume %s)  [plan only]" % amb.get("volume", "")
               if amb.get("sound") else ""))

    def _on_amb_set(self):
        self.plan["ambience"] = {"sound": self.amb_sound.get().strip(),
                                 "volume": self._float(self.amb_vol.get(), 0.8)}
        self._refresh_ambience()
        self._refresh_preview()

    def _on_amb_clear(self):
        self.plan["ambience"] = {"sound": "", "volume": 0.8}
        self._refresh_ambience()
        self._refresh_preview()

    @staticmethod
    def _float(text, default):
        try:
            return float(text)
        except (TypeError, ValueError):
            return default

    # ------------------------------------------------------------------ preview
    def _refresh_preview(self):
        self._sync_plan_from_ui()
        prev = fx_plan.build_preview(self.plan, self.data, self.mood_mod)
        self.preview_text.config(state="normal")
        self.preview_text.delete("1.0", "end")
        self.preview_text.insert("end", prev["text"])
        if prev["gsc"]:
            self.preview_text.insert("end", "\n--- GSC (map_mood.gsc_for, read-only) ---\n")
            self.preview_text.insert("end", prev["gsc"])
        self.preview_text.config(state="disabled")
        self.preview_warn.config(
            text=(" | ".join(prev["unproven"]) if prev["unproven"]
                  else "No unproven items in this plan."))
        self._draw_diagram(prev)

    def _draw_diagram(self, prev):
        cv = self.canvas
        cv.delete("all")
        d = prev["diagram"]
        b = d["bounds"]
        w, h = 380, 340
        sx = w / max(1e-6, (b["x_max"] - b["x_min"]))
        sy = h / max(1e-6, (b["y_max"] - b["y_min"]))
        s = min(sx, sy)

        def px(x):
            return (x - b["x_min"]) * s

        def py(y):
            return h - (y - b["y_min"]) * s

        cv.create_rectangle(2, 2, w - 2, h - 2, outline="#888888")
        cv.create_text(8, 8, anchor="nw",
                       text="Plan sketch - %s (plan units, not game units)"
                       % prev["map_key"], fill="#555555")
        if prev["sun_hex"]:
            cv.create_rectangle(w - 92, 8, w - 8, 26, fill=prev["sun_hex"],
                                outline="#555555")
            cv.create_text(w - 96, 17, anchor="e", text="sun", fill="#555555")
        for lm in d["lamps"]:
            if not isinstance(lm.get("x"), (int, float)):
                continue
            x, y = px(lm["x"]), py(lm["y"])
            c = lm.get("color") or [1, 1, 1]
            try:
                col = "#%02x%02x%02x" % tuple(round(max(0, min(1, float(v))) * 255)
                                              for v in c)
            except (TypeError, ValueError):
                col = "#ffff88"
            cv.create_oval(x - 5, y - 5, x + 5, y + 5, fill=col, outline="#333333")
            cv.create_text(x + 8, y, anchor="w", text="lamp %s" % lm["id"],
                           fill="#333333")
        for sp in d["spots"]:
            if not isinstance(sp.get("x"), (int, float)):
                continue
            x, y = px(sp["x"]), py(sp["y"])
            cv.create_rectangle(x - 5, y - 5, x + 5, y + 5, fill="#7fb3ff",
                                outline="#1f4e79")
            cv.create_text(x + 8, y + 10, anchor="w",
                           text="spot %s (%s)" % (sp["id"], sp["effect"]),
                           fill="#1f4e79")
        if not d["spots"] and not d["lamps"]:
            cv.create_text(w // 2, h // 2, text="No spots or lamps yet.",
                           fill="#888888")

    # ------------------------------------------------------------------ actions
    def _on_validate(self):
        self._sync_plan_from_ui()
        rows = fx_plan.validate_plan(self.plan, self.data, self.mood_mod)
        if self.mood_mod is not None and self.data is not None:
            rows += fx_plan.validate_data(self.data, self.mood_mod)
        errs = [r for r in rows if r[0] == "error"]
        msg = "\n".join("[%s] %s: %s" % (lv.upper(), w, t) for lv, w, t in rows)
        messagebox.showinfo(TITLE, msg or "(no findings)")
        self._set_status("Validation: %d error(s), %d finding(s)."
                         % (len(errs), len(rows)))

    def _on_save_plan(self):
        self._sync_plan_from_ui()
        os.makedirs(PLANS_DIR, exist_ok=True)
        path = filedialog.asksaveasfilename(title="Save FX plan",
                                            initialdir=PLANS_DIR,
                                            initialfile=(self.plan.get("map_key") or "plan") + ".json",
                                            defaultextension=".json",
                                            filetypes=[("JSON", "*.json")])
        if not path:
            return
        try:
            fx_plan.save_plan(self.plan, path)
            self.plan_path = path
            self._set_status("Plan saved to %s" % path)
        except OSError as e:
            messagebox.showerror(TITLE, "Could not save plan: %s" % e)

    def _on_load_plan(self):
        path = filedialog.askopenfilename(title="Load FX plan",
                                          initialdir=PLANS_DIR if os.path.isdir(PLANS_DIR) else None,
                                          filetypes=[("JSON", "*.json")])
        if not path:
            return
        try:
            self.plan = fx_plan.load_plan(path)
            self.plan_path = path
            self.mapkey_entry.delete(0, "end")
            self.mapkey_entry.insert(0, self.plan.get("map_key", ""))
            self._refresh_all()
            self._set_status("Plan loaded from %s" % path)
        except (OSError, ValueError) as e:
            messagebox.showerror(TITLE, "Could not load plan: %s" % e)

    def _on_export_gsc(self):
        self._sync_plan_from_ui()
        if str(self.target.get()).upper() != "BO7":
            messagebox.showinfo(
                TITLE, "Target %s: no mood export for this game yet.\n\n"
                       "The mood block uses BO7 builtins (lighting bank, visionset, sun) through "
                       "tools\\map_mood.py. BO3 lighting lives in Radiant (lights, sun, vision files) "
                       "and is not written by this maker. Switch Target to BO7 to export."
                % self.target.get())
            return
        if self.mood_mod is None:
            messagebox.showerror(
                TITLE, "map_mood.py is not loaded, so no GSC can be exported.\n"
                       "Point the maker at your tools dir first.\n"
                       "Spots / lamps / ambience are never exported as GSC.")
            return
        prev = fx_plan.build_preview(self.plan, self.data, self.mood_mod)
        if not prev["gsc"]:
            messagebox.showerror(TITLE, "GSC export refused:\n%s" % prev["gsc_note"])
            return
        path = filedialog.asksaveasfilename(title="Export mood GSC (map_mood output)",
                                            defaultextension=".gsc",
                                            filetypes=[("GSC", "*.gsc")])
        if not path:
            return
        header = ("// Mood GSC for %s, preset %s.\n"
                  "// Generated by fx_lighting_maker via map_mood.gsc_for() - do not edit by hand.\n"
                  "// Wiring into a pack is map_import.mood_zs_gsc()'s job.\n"
                  "// Spots / lamps / ambience are NOT in this file: they have no repo apply path.\n\n"
                  % (self.plan.get("map_key"), self.plan.get("preset")))
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(header + prev["gsc"])
            self._set_status("Mood GSC exported to %s" % path)
        except OSError as e:
            messagebox.showerror(TITLE, "Could not export GSC: %s" % e)


def main():
    app = Maker()
    app.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
