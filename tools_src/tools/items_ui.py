"""Blackwing Augments Maker: the AMMO MODS and FIELD UPGRADES part of the window (mixed into perk_maker.pyw's App).
Data + rules: tools\\items_gen.py. Tkinter only."""
import copy
import datetime
import json
import os
import time
import tkinter as tk
from tkinter import colorchooser, messagebox, ttk

import items_gen as IG
import perks_gen as G

APP = "Blackwing Augments Maker"
KINDS = ("ammo", "field")
TITLE = {"perk": "PERKS", "ammo": "AMMO MODS", "field": "FIELD UPGRADES"}
HOST = None   # the perk_maker module (set by it): load_png, ScrollFrame, SymbolPicker, PREVIEW


def nice(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return str(v)
    return ("%d" % v) if v == int(v) else ("%g" % v)


def fnum(s, default=None):
    try:
        return float(str(s).strip().replace("%", ""))
    except (TypeError, ValueError):
        return default


class ItemsMixin:
    # ---------------------------------------------------------------- data
    def items_load(self):
        self.items, self.ires, self.behs, self.isync = {}, {}, {}, []
        for k in KINDS:
            d = IG.load_items(k, create=True)
            ch = IG.sync_from_files(k, d)
            if ch:
                IG.save_items(k, d)
                self.isync += ch
            self.items[k] = d
            lst = IG.research_entries(k)
            self.ires[k] = {e.get("id"): e for e in lst}
            self.behs[k] = IG.behaviors(k, d["items"], lst)
            IG.attach_original_trees(self.behs[k], lst)
        self.iknown = IG.gsc_known()
        self.ibo7 = {k: IG.bo7_names(k, list(self.ires[k].values())) for k in KINDS}
        self.idirty = {k: set() for k in KINDS}
        self.irdirty = {k: set() for k in KINDS}
        self.iremoved = {k: [] for k in KINDS}
        self.iicon_jobs = {k: {} for k in KINDS}

    def item(self, kind, n):
        for it in self.items[kind]["items"]:
            if it["n"] == n:
                return it
        return None

    def cur_item(self):
        if self.cur and self.cur[0] in KINDS:
            return self.cur[0], self.item(self.cur[0], self.cur[1])
        return None, None

    def item_saved_ids(self, kind):
        try:
            return {it["id"] for it in G.load_json_file(IG.ITEMS_JSON[kind])["items"]}
        except (OSError, ValueError, KeyError):
            return set()

    def item_problems(self, kind, it):
        out = list(IG.validate_item(kind, it, self.items[kind]["items"], self.behs[kind], self.ibo7[kind]))
        e = self.ires[kind].get(it["id"])
        if e and not e.get("hide_ours"):
            out += [(l, "research: " + m) for l, n, m in
                    IG.slot_problems(kind, int(it.get("behavior") or it["n"]), e.get("slots") or [], self.behs[kind], self.iknown[kind])]
        return out

    def items_dirty_count(self):
        n = 0
        for k in KINDS:
            ns = set(self.idirty[k]) | {it["n"] for it in self.items[k]["items"] if it["id"] in self.irdirty[k]}
            n += len(ns) + len(self.iremoved[k])
        return n

    def items_pending(self):
        out = {}
        for k in KINDS:
            ids = {it["id"] for it in self.items[k]["items"]}
            dirty = set(self.idirty[k]) | {it["n"] for it in self.items[k]["items"] if it["id"] in self.irdirty[k]}
            out[k] = {"items": self.items[k]["items"], "dirty": sorted(dirty), "removed": self.iremoved[k],
                      "research": {i: self.ires[k].get(i) for i in self.irdirty[k] if i in ids},
                      "icon_jobs": list(self.iicon_jobs[k].values())}
        return out

    def items_local_errors(self):
        errs = []
        for k in KINDS:
            for it in self.items[k]["items"]:
                if it["n"] in self.idirty[k] or it["id"] in self.irdirty[k]:
                    errs += ["%s: %s" % (it["name"], m) for l, m in self.item_problems(k, it) if l == "ERROR"]
        return errs

    # ---------------------------------------------------------------- list
    def items_fill_list(self, kind, q, f):
        n = 0
        for it in self.items[kind]["items"]:
            if q and q not in it["name"].lower() and q not in it["id"] and q not in it["desc"].lower():
                continue
            if f == "Made with the Maker" and it.get("made_by") != "perk_maker":
                continue
            dirty = it["n"] in self.idirty[kind] or it["id"] in self.irdirty[kind]
            if f == "Changed (not saved)" and not dirty:
                continue
            probs = self.item_problems(kind, it) if f == "Has problems" else None
            if f == "Has problems" and not probs:
                continue
            bo7 = bool(it.get("bo7_duplicate"))
            label = "%s%d  %s" % ("[BO7] " if bo7 else "", it["n"], it["name"])
            tags = ["bo7"] if bo7 else []
            if dirty:
                tags.append("dirty")
                label += "  *"
            img = self.item_thumb(kind, it)
            kw = {"image": img} if img else {}
            beh = self.behs[kind].get(int(it.get("behavior") or it["n"]), {})
            does = ("like " + beh.get("name", "?")) if int(it.get("behavior") or it["n"]) != it["n"] else (
                ("%d s" % int(it.get("cd", 0))) if kind == "field" else "ammo mod")
            self.tree.insert("", "end", iid="%s:%d" % (kind, it["n"]), text=label, values=(does,), tags=tags, **kw)
            n += 1
        return n

    def item_thumb(self, kind, it):
        key = "%s:%s" % (kind, it["id"])
        if key not in self.list_imgs:
            load_png = HOST.load_png
            self.list_imgs[key] = load_png(os.path.join(G.AUG_IMAGES, "bw_aug_%s_%s.png" % (kind, it["id"])), 32)
        return self.list_imgs[key]

    # ---------------------------------------------------------------- the ITEM tab
    def build_item_tab(self):
        t = self.tab_item
        self.iv = {k: tk.StringVar() for k in ("name", "id", "desc", "rgb", "beh", "cd", "img")}
        self.ist = {k: tk.StringVar() for k in ("chance", "damage", "cooldown", "radius", "heal", "power", "duration")}
        f = ttk.Frame(t)
        f.pack(fill="both", expand=True, padx=14, pady=10)
        self.i_head2 = ttk.Label(f, text="", style="Head.TLabel")
        self.i_head2.grid(row=0, column=0, columnspan=6, sticky="w", pady=(0, 8))
        r = 1

        def lab(text, row, col=0):
            ttk.Label(f, text=text).grid(row=row, column=col, sticky="w", pady=4, padx=(0, 6))
        lab("Name", r)
        ttk.Entry(f, textvariable=self.iv["name"], width=36, font=("Segoe UI", 11)).grid(row=r, column=1, columnspan=3, sticky="w")
        r += 1
        lab("id", r)
        ttk.Entry(f, textvariable=self.iv["id"], width=36, state="readonly").grid(row=r, column=1, columnspan=3, sticky="w")
        r += 1
        lab("Description", r)
        ttk.Entry(f, textvariable=self.iv["desc"], width=96).grid(row=r, column=1, columnspan=5, sticky="we")
        r += 1
        lab("Colour", r)
        cf = ttk.Frame(f)
        cf.grid(row=r, column=1, columnspan=3, sticky="w")
        self.i_sw2 = tk.Label(cf, text="", width=6, bg="#000000")
        self.i_sw2.pack(side="left")
        ttk.Entry(cf, textvariable=self.iv["rgb"], width=9).pack(side="left", padx=6)
        ttk.Button(cf, text="Pick colour...", command=self.item_pick_colour).pack(side="left")
        r += 1
        lab("Works like", r)
        self.beh_cb = ttk.Combobox(f, textvariable=self.iv["beh"], state="readonly", width=44)
        self.beh_cb.grid(row=r, column=1, columnspan=4, sticky="w")
        r += 1
        self.beh_ex = ttk.Label(f, text="", style="Dim.TLabel", wraplength=760)
        self.beh_ex.grid(row=r, column=1, columnspan=5, sticky="w")
        r += 1
        self.cd_lab = ttk.Label(f, text="Cooldown (seconds)")
        self.cd_lab.grid(row=r, column=0, sticky="w", pady=4)
        self.cd_sp = ttk.Spinbox(f, from_=5, to=600, increment=5, textvariable=self.iv["cd"], width=8)
        self.cd_sp.grid(row=r, column=1, sticky="w")
        r += 1
        ttk.Label(f, text="Strength (percent of the original it works like; 100 = the same)", style="Big.TLabel").grid(
            row=r, column=0, columnspan=6, sticky="w", pady=(10, 2))
        r += 1
        self.st_frame = ttk.Frame(f)
        self.st_frame.grid(row=r, column=0, columnspan=6, sticky="w")
        r += 1
        ttk.Label(f, text="Checks:", style="Big.TLabel").grid(row=r, column=0, sticky="w", pady=(12, 2))
        r += 1
        self.i_probs = tk.Text(f, height=7, bg="#242a35", fg="#e8edf5", relief="flat", wrap="word", font=("Segoe UI", 10))
        self.i_probs.grid(row=r, column=0, columnspan=6, sticky="nsew")
        for tag, col in (("ERROR", "#f87171"), ("WARN", "#fbbf24"), ("OK", "#4ade80")):
            self.i_probs.tag_configure(tag, foreground=col)
        f.rowconfigure(r, weight=1)
        f.columnconfigure(5, weight=1)
        r += 1
        bf = ttk.Frame(f)
        bf.grid(row=r, column=0, columnspan=6, sticky="w", pady=8)
        self.iremove_b = ttk.Button(bf, text="Remove this one", command=self.item_remove)
        self.iremove_b.pack(side="left")
        ttk.Label(bf, text="  (only ones made with the Maker, and only the last one)", style="Dim.TLabel").pack(side="left")
        self.ilock = False
        self.iafter = None
        for v in list(self.iv.values()) + list(self.ist.values()):
            v.trace_add("write", lambda *a: self.item_form_changed())

    def beh_label(self, kind, n):
        b = self.behs[kind].get(n, {})
        return "%d. %s%s" % (n, b.get("name", "?"), "  (BO7 has it)" if b.get("bo7") else "")

    def fill_item_tab(self):
        kind, it = self.cur_item()
        if it is None:
            return
        self.ilock = True
        try:
            hidden = bool(it.get("bo7_duplicate"))
            self.i_head2.configure(text="%s %d  %s%s" % (IG.KIND_WORD[kind].upper(), it["n"], it["name"],
                                                         "   [BO7] hidden: BO7 has it itself (read-only)" if hidden else ""))
            for k in ("name", "id", "desc", "rgb", "img"):
                self.iv[k].set(str(it.get(k, "")))
            self.beh_cb.configure(values=[self.beh_label(kind, n) for n in sorted(self.behs[kind])],
                                  state="disabled" if hidden else "readonly")
            self.iv["beh"].set(self.beh_label(kind, int(it.get("behavior") or it["n"])))
            if kind == "field":
                self.cd_lab.grid()
                self.cd_sp.grid()
                self.iv["cd"].set(str(it.get("cd", 60)))
            else:
                self.cd_lab.grid_remove()
                self.cd_sp.grid_remove()
            for w in self.st_frame.winfo_children():
                w.destroy()
            st = dict(zip(IG.STRENGTH[kind], IG.strength_of(kind, it)))
            for i, k in enumerate(IG.STRENGTH[kind]):
                ttk.Label(self.st_frame, text=k.capitalize()).grid(row=0, column=i * 2, sticky="w", padx=(0, 4))
                self.ist[k].set(str(st[k]))
                e = ttk.Entry(self.st_frame, textvariable=self.ist[k], width=6, justify="center")
                e.grid(row=0, column=i * 2 + 1, padx=(0, 14))
                if hidden:
                    e.configure(state="disabled")
                ttk.Label(self.st_frame, text=IG.STRENGTH_PLAIN[k], style="Dim.TLabel").grid(row=1, column=i * 2, columnspan=2, sticky="w")
            last = max(x["n"] for x in self.items[kind]["items"])
            self.iremove_b.configure(state="normal" if (it.get("made_by") == "perk_maker" and it["n"] == last) else "disabled")
        finally:
            self.ilock = False
        self.item_after_form(kind, it)

    def item_after_form(self, kind, it):
        try:
            self.i_sw2.configure(bg="#" + it["rgb"])
        except tk.TclError:
            pass
        b = self.behs[kind].get(int(it.get("behavior") or it["n"]), {})
        self.beh_ex.configure(text="Game code of %s: %s" % (b.get("name", "?"), b.get("desc", "")))
        self.i_probs.delete("1.0", "end")
        probs = self.item_problems(kind, it)
        if not probs:
            self.i_probs.insert("end", "No problems found.\n", "OK")
        for l, m in probs:
            self.i_probs.insert("end", ("PROBLEM: " if l == "ERROR" else "Note: ") + m + "\n", l)

    def item_pick_colour(self):
        kind, it = self.cur_item()
        if it is None or it.get("bo7_duplicate"):
            return
        c = colorchooser.askcolor(color="#" + it["rgb"], parent=self.root)
        if c and c[1]:
            self.iv["rgb"].set(c[1].lstrip("#").lower())

    def item_form_changed(self):
        if self.ilock:
            return
        if self.iafter:
            self.root.after_cancel(self.iafter)
        self.iafter = self.root.after(350, self.item_apply_form)

    def item_apply_form(self):
        self.iafter = None
        kind, it = self.cur_item()
        if it is None or it.get("bo7_duplicate"):
            return
        new = copy.deepcopy(it)
        new["name"] = self.iv["name"].get()
        new["desc"] = self.iv["desc"].get()
        rgb = self.iv["rgb"].get().strip().lstrip("#").lower()
        if len(rgb) == 6 and all(c in "0123456789abcdef" for c in rgb):
            new["rgb"] = rgb
        try:
            new["behavior"] = int(self.iv["beh"].get().split(".")[0])
        except ValueError:
            pass
        if kind == "field":
            c = fnum(self.iv["cd"].get())
            if c is not None:
                new["cd"] = int(c)
        st = {}
        for k in IG.STRENGTH[kind]:
            v = fnum(self.ist[k].get())
            st[k] = int(v) if v is not None else IG.strength_of(kind, it)[IG.STRENGTH[kind].index(k)]
        if any(v != 100 for v in st.values()):
            new["strength"] = st
        else:
            new.pop("strength", None)
        if it.get("made_by") == "perk_maker" and it["id"] not in self.item_saved_ids(kind) and new["name"] != it["name"]:
            used = {x["id"] for x in self.items[kind]["items"] if x is not it}
            base = IG.lua_id(new["name"]).strip("_") or "new_item"
            nid, k2 = base, 2
            while nid in used:
                nid = "%s_%d" % (base, k2)
                k2 += 1
            new["id"] = nid
        if json.dumps(new, sort_keys=True) == json.dumps(it, sort_keys=True):
            self.item_after_form(kind, it)
            return
        self.ichange(kind, it["n"], new, label="edit " + it["name"])

    # ---------------------------------------------------------------- changes + undo
    def ichange(self, kind, n, new_item=None, research=None, label="change", coalesce=True):
        it = self.item(kind, n)
        u = {"kind": "iedit", "ik": kind, "n": n, "item": copy.deepcopy(it), "label": label, "t": time.time(),
             "research": copy.deepcopy(self.ires[kind].get(it["id"])), "rid": it["id"], "dirty": n in self.idirty[kind],
             "rdirty": it["id"] in self.irdirty[kind], "job": copy.deepcopy(self.iicon_jobs[kind].get(it["id"]))}
        last = self.undo[-1] if self.undo else None
        if not (coalesce and last and last["kind"] == "iedit" and last["ik"] == kind and last["n"] == n and last["label"] == label
                and time.time() - last["t"] < 2.0):
            self.undo.append(u)
            del self.undo[:-60]
        elif last:
            last["t"] = time.time()
        if new_item is not None:
            if new_item["id"] != it["id"]:
                r = self.ires[kind].pop(it["id"], None)
                if r is not None:
                    r["id"] = new_item["id"]
                    self.ires[kind][new_item["id"]] = r
                if it["id"] in self.irdirty[kind]:
                    self.irdirty[kind].discard(it["id"])
                    self.irdirty[kind].add(new_item["id"])
                j = self.iicon_jobs[kind].pop(it["id"], None)
                if j:
                    j["id"] = new_item["id"]
                    self.iicon_jobs[kind][new_item["id"]] = j
            it.clear()
            it.update(new_item)
            self.idirty[kind].add(n)
            if it["id"] in self.iicon_jobs[kind]:
                self.iicon_jobs[kind][it["id"]].update({"rgb": it["rgb"], "name": it["name"]})
            e = self.ires[kind].get(it["id"])
            if e is not None:
                e["name"] = it["name"]
        if research is not None:
            self.ires[kind][it["id"]] = research
            self.irdirty[kind].add(it["id"])
        self.changed()
        self.item_after_form(kind, it)
        iid = "%s:%d" % (kind, n)
        if self.tree.exists(iid):
            self.tree.item(iid, text="%d  %s  *" % (it["n"], it["name"]), tags=("dirty",))

    def item_undo(self, u):
        kind = u["ik"]
        if u["kind"] == "iadd":
            it = self.item(kind, u["n"])
            if it:
                self.items[kind]["items"].remove(it)
                self.ires[kind].pop(it["id"], None)
                self.iicon_jobs[kind].pop(it["id"], None)
                self.irdirty[kind].discard(it["id"])
            self.idirty[kind].discard(u["n"])
            self.cur = (kind, self.items[kind]["items"][-1]["n"])
        elif u["kind"] == "iremove":
            self.items[kind]["items"].append(u["item"])
            self.items[kind]["items"].sort(key=lambda x: x["n"])
            self.iremoved[kind] = [r for r in self.iremoved[kind] if r["n"] != u["item"]["n"]]
            if u["research"] is not None:
                self.ires[kind][u["item"]["id"]] = u["research"]
            self.cur = (kind, u["item"]["n"])
        else:
            it = self.item(kind, u["n"])
            if it is not None:
                if it["id"] != u["rid"]:
                    self.ires[kind].pop(it["id"], None)
                    self.iicon_jobs[kind].pop(it["id"], None)
                    self.irdirty[kind].discard(it["id"])
                it.clear()
                it.update(u["item"])
                if u["research"] is None:
                    self.ires[kind].pop(u["rid"], None)
                else:
                    self.ires[kind][u["rid"]] = u["research"]
                if not u["dirty"]:
                    self.idirty[kind].discard(u["n"])
                if not u["rdirty"]:
                    self.irdirty[kind].discard(u["rid"])
                if u["job"] is None:
                    self.iicon_jobs[kind].pop(u["rid"], None)
                else:
                    self.iicon_jobs[kind][u["rid"]] = u["job"]
            self.cur = (kind, u["n"])

    # ---------------------------------------------------------------- new / duplicate / remove
    def item_add(self, kind, it, research):
        it = copy.deepcopy(it)
        it["n"] = max(x["n"] for x in self.items[kind]["items"]) + 1
        it["made_by"] = "perk_maker"
        research = copy.deepcopy(research)
        research.update({"id": it["id"], "idx": it["n"], "name": it["name"], "copy_of": None,
                         "ref": ("bwaug_a_" if kind == "ammo" else "bwaug_f_") + str(it["n"])})
        self.items[kind]["items"].append(it)
        self.ires[kind][it["id"]] = research
        self.idirty[kind].add(it["n"])
        self.irdirty[kind].add(it["id"])
        self.iicon_jobs[kind][it["id"]] = {"id": it["id"], "n": it["n"], "name": it["name"], "symbol": it.get("icon_symbol") or
                                           IG.FALLBACK_SYMBOL[kind], "rgb": it["rgb"]}
        self.undo.append({"kind": "iadd", "ik": kind, "n": it["n"], "label": "add " + it["name"], "t": time.time()})
        self.changed()
        self.set_mode(kind)
        self.select((kind, it["n"]))
        self.say("Added %s as %s %d. Press 1. Check, then 2. Save & Build." % (it["name"], IG.KIND_WORD[kind], it["n"]))

    def item_duplicate(self):
        kind, it = self.cur_item()
        if it is None:
            return
        q = copy.deepcopy(it)
        for k in ("gsc_name", "gsc_cd", "icon_symbol_was", "bo7_duplicate"):
            q.pop(k, None)
        q["name"] = it["name"] + " Copy"
        used = {x["id"] for x in self.items[kind]["items"]}
        base = IG.lua_id(q["name"]).strip("_")
        nid, k2 = base, 2
        while nid in used:
            nid = "%s_%d" % (base, k2)
            k2 += 1
        q["id"] = nid
        q["n"] = max(x["n"] for x in self.items[kind]["items"]) + 1
        q["made_by"] = "perk_maker"
        q["behavior"] = int(it.get("behavior") or it["n"])
        q["icon_symbol"] = it.get("icon_symbol") or it.get("icon_symbol_was") or IG.FALLBACK_SYMBOL[kind]
        src = self.ires[kind].get(it["id"]) or {}
        slots = copy.deepcopy(src.get("slots") or src.get("slots_if_kept") or IG.research_template(kind, q["behavior"], self.behs[kind]))
        r = {"id": q["id"], "idx": q["n"], "name": q["name"], "copy_of": None, "source": "augments maker %s (copy of %s)"
             % (datetime.date.today().isoformat(), it["id"]), "slots": slots}
        NewItemWizard(self, kind, start=(q, r))

    def item_remove(self):
        kind, it = self.cur_item()
        if it is None or it.get("made_by") != "perk_maker" or it["n"] != max(x["n"] for x in self.items[kind]["items"]):
            return
        if not messagebox.askyesno(APP, "Remove %s (%s %d)? You can Undo this before Save & Build." % (it["name"], IG.KIND_WORD[kind], it["n"])):
            return
        self.undo.append({"kind": "iremove", "ik": kind, "item": copy.deepcopy(it), "research": copy.deepcopy(self.ires[kind].get(it["id"])),
                          "label": "remove " + it["name"], "t": time.time()})
        self.items[kind]["items"].remove(it)
        if it["id"] in self.item_saved_ids(kind):
            self.iremoved[kind].append({"n": it["n"], "id": it["id"]})
        self.ires[kind].pop(it["id"], None)
        self.irdirty[kind].discard(it["id"])
        self.iicon_jobs[kind].pop(it["id"], None)
        self.idirty[kind].discard(it["n"])
        self.changed()
        self.refresh_list()
        self.select((kind, self.items[kind]["items"][-1]["n"]))

    # ---------------------------------------------------------------- research (shared 3x3 editor, item side)
    def item_res_options(self, kind, it, slot_n):
        b = self.behs[kind].get(int(it.get("behavior") or it["n"]), {})
        if slot_n == 9:
            return [("extra_minor_slot", IG.GENERIC_PLAIN["extra_minor_slot"])]
        opts = [(g, IG.GENERIC_PLAIN[g]) for g in IG.GENERIC[kind]]
        opts += [(g, IG.effect_plain(kind, g, b)) for g in sorted((b.get("effects") or {}).keys())]
        return opts

    def item_res_template(self):
        kind, it = self.cur_item()
        if it is None or it.get("bo7_duplicate"):
            return
        e = copy.deepcopy(self.ires[kind].get(it["id"]) or {"id": it["id"], "idx": it["n"], "name": it["name"], "copy_of": None})
        if e.get("slots") and not messagebox.askyesno(APP, "Replace all 9 slots of %s?" % it["name"]):
            return
        e["slots"] = IG.research_template(kind, int(it.get("behavior") or it["n"]), self.behs[kind])
        self.ichange(kind, it["n"], research=e, label="template", coalesce=False)
        self.fill_res_tab()

    def item_fill_res_tab(self):
        """the shared 3x3 slot editor, for an ammo mod / field upgrade"""
        kind, it = self.cur_item()
        if it is None:
            return
        e = self.ires[kind].get(it["id"])
        if it.get("bo7_duplicate") or (e and e.get("hide_ours")):
            self.r_head.configure(text="[BO7] %s: hidden, BO7's own %s and tree are used (read-only)" % (it["name"], e.get("copy_of") if e else ""))
            self.r_probs.insert("end", "Owner 11-29: our copies of BO7 items stay hidden on the Augments page.", "OK")
            return
        if not e or not e.get("slots"):
            self.r_head.configure(text="%s has no research tree yet" % it["name"])
            ttk.Button(self.r_grid, text="Make one from the template", command=self.item_res_template).grid()
            return
        self.r_head.configure(text="%s - research slots (works like %s)" % (it["name"], self.behs[kind].get(int(it.get("behavior") or it["n"]), {}).get("name", "?")))
        beh = self.behs[kind].get(int(it.get("behavior") or it["n"]), {})
        lock = {"on": True}
        for s in sorted(e["slots"], key=lambda x: int(x["slot"])):
            n = int(s["slot"])
            opts = self.item_res_options(kind, it, n)
            labels = {g: l for g, l in opts}
            f = ttk.LabelFrame(self.r_grid, text="Slot %d - %s" % (n, "EXTRA SLOT" if n == 9 else str(s.get("kind", "")).upper()))
            f.grid(row=(n - 1) // 3, column=(n - 1) % 3, padx=4, pady=4, sticky="nsew")
            self.r_grid.columnconfigure((n - 1) % 3, weight=1)
            nv = tk.StringVar(value=s.get("name", ""))
            ttk.Label(f, text="Name").grid(row=0, column=0, sticky="w")
            ttk.Entry(f, textvariable=nv, width=26).grid(row=0, column=1, columnspan=2, sticky="we", padx=4, pady=1)
            ev = tk.StringVar(value=labels.get(s.get("gsc_effect"), str(s.get("gsc_effect"))))
            ttk.Label(f, text="Does").grid(row=1, column=0, sticky="w")
            ttk.Combobox(f, textvariable=ev, state="readonly", width=34, values=[l for g, l in opts]).grid(
                row=1, column=1, columnspan=2, sticky="we", padx=4, pady=1)
            vv = tk.StringVar(value=nice(s.get("value")))
            ttk.Label(f, text="Value").grid(row=2, column=0, sticky="w")
            ve = ttk.Entry(f, textvariable=vv, width=8)
            ve.grid(row=2, column=1, sticky="w", padx=4, pady=1)
            if n == 9:
                ve.configure(state="disabled")
            tv = tk.StringVar(value=s.get("effect", ""))
            ttk.Label(f, text="Text").grid(row=3, column=0, sticky="w")
            ttk.Entry(f, textvariable=tv, width=30).grid(row=3, column=1, columnspan=2, sticky="we", padx=4, pady=1)
            pic = s.get("icon_image") or ""
            ttk.Label(f, text="Picture: " + (pic.replace("bw_aug_slotsym_", "").rsplit("_", 1)[0] if pic else "automatic"),
                      style="Dim.TLabel").grid(row=4, column=0, columnspan=2, sticky="w")
            ttk.Button(f, text="Pick...", command=lambda n=n: self.pick_slot_pic(n)).grid(row=4, column=2, sticky="e", padx=4)
            f.columnconfigure(1, weight=1)

            def ch(*a, n=n, nv=nv, ev=ev, vv=vv, tv=tv, s=s, opts=opts):
                if lock["on"]:
                    return
                r = copy.deepcopy(self.ires[kind][it["id"]])
                sl = [x for x in r["slots"] if int(x["slot"]) == n][0]
                old_auto = IG.slot_text(kind, sl.get("gsc_effect"), sl.get("value"), beh) == sl.get("effect")
                sl["name"] = nv.get()
                sl["gsc_effect"] = next((g for g, l in opts if l == ev.get()), sl.get("gsc_effect"))
                v = fnum(vv.get(), 0)
                sl["value"] = 1 if n == 9 else (int(v) if v == int(v) else v)
                auto_txt = IG.slot_text(kind, sl["gsc_effect"], sl["value"], beh)
                sl["effect"] = auto_txt if (old_auto and tv.get() == s.get("effect")) else tv.get()
                sl["needs_gsc"] = sl["gsc_effect"] not in IG.GENERIC_PLAIN
                s.update(sl)
                self.ichange(kind, it["n"], research=r, label="slot %d" % n)
                if sl["effect"] != tv.get():
                    lock["on"] = True
                    tv.set(sl["effect"])
                    lock["on"] = False
                self.item_show_res_probs(kind, it)
            for v in (nv, ev, vv, tv):
                v.trace_add("write", ch)
        lock["on"] = False
        self.item_show_res_probs(kind, it)

    def item_show_res_probs(self, kind, it):
        self.r_probs.delete("1.0", "end")
        e = self.ires[kind].get(it["id"]) or {}
        ps = IG.slot_problems(kind, int(it.get("behavior") or it["n"]), e.get("slots") or [], self.behs[kind], self.iknown[kind])
        if not ps:
            self.r_probs.insert("end", "All 9 slots do something on this %s." % IG.KIND_WORD[kind], "OK")
        for l, n, m in ps:
            self.r_probs.insert("end", ("PROBLEM: " if l == "ERROR" else "Note: ") + m + "\n", l)

    def item_pick_slot_pic(self, n):
        kind, it = self.cur_item()
        if it is None or it.get("bo7_duplicate"):
            return

        def done(sym):
            r = copy.deepcopy(self.ires[kind][it["id"]])
            sl = [x for x in r["slots"] if int(x["slot"]) == n][0]
            if sym is None:
                sl.pop("icon_image", None)
            else:
                stem = "bw_aug_slotsym_%s_%s" % (sym.replace("+", "_"), it["rgb"])
                sl["icon_image"] = stem
                self.slot_icons[stem] = {"symbol": sym, "rgb": it["rgb"]}
            self.ichange(kind, it["n"], research=r, label="slot picture", coalesce=False)
            self.fill_res_tab()
        HOST.SymbolPicker(self, "Picture for slot %d" % n, done, allow_auto=True)

    def item_fill_icon_tab(self):
        kind, it = self.cur_item()
        if it is None:
            return
        self.i_head.configure(text="%s - icon%s" % (it["name"], "  [BO7] (hidden, read-only)" if it.get("bo7_duplicate") else ""))
        im = HOST.load_png(os.path.join(G.AUG_IMAGES, "bw_aug_%s_%s.png" % (kind, it["id"])))
        self.i_imgs["now"] = im
        self.i_now.configure(image=im or "", text="" if im else "(no icon yet - made at Save & Build)", width=0 if im else 34,
                             height=0 if im else 16)
        self.i_imgs["badge"] = None
        self.i_badge.configure(image="", text="")
        self.i_sym.set(it.get("icon_symbol") or it.get("icon_symbol_was") or IG.FALLBACK_SYMBOL[kind])
        self.i_sw.configure(bg="#" + it["rgb"])
        job = self.iicon_jobs[kind].get(it["id"])
        self.i_note.configure(text=("New icon waiting for Save & Build (%s)." % job["symbol"]) if job else
                              "The icon stays as it is unless you pick a picture here.")
        self.i_imgs["new"] = None
        self.i_new.configure(image="", text="pick a picture, then 'Make preview'", width=34, height=16)

    def item_icon_use(self):
        kind, it = self.cur_item()
        if it is None or it.get("bo7_duplicate"):
            return
        new = copy.deepcopy(it)
        new["icon_symbol"] = self.i_sym.get()
        self.ichange(kind, it["n"], new, label="icon", coalesce=False)
        self.iicon_jobs[kind][it["id"]] = {"id": it["id"], "n": it["n"], "name": it["name"], "symbol": self.i_sym.get(), "rgb": it["rgb"]}
        self.changed()
        self.item_fill_icon_tab()


# ===================================================================================================== the wizard
class NewItemWizard(tk.Toplevel):
    STEPS = ["Name", "Works like", "Numbers", "Colour + icon", "Research slots", "Review"]

    def __init__(self, app, kind, start=None):
        super().__init__(app.root)
        self.app, self.kind = app, kind
        self.title("NEW %s - step by step" % IG.KIND_WORD[kind].upper())
        self.configure(bg="#1b1f27")
        self.geometry("900x660")
        self.transient(app.root)
        behs = app.behs[kind]
        if start is None:
            first = min(n for n, b in behs.items() if not b["bo7"])
            self.it = IG.new_item_defaults(kind, app.items[kind], behs, "New " + IG.KIND_WORD[kind].title(), first)
            self.research = {"id": self.it["id"], "idx": self.it["n"], "name": self.it["name"], "copy_of": None,
                             "source": "augments maker " + datetime.date.today().isoformat(),
                             "slots": IG.research_template(kind, first, behs)}
            self.touched = False
        else:
            self.it, self.research = start
            self.touched = True
        self.step = 0
        self.prev_img = None
        head = ttk.Frame(self)
        head.pack(fill="x", padx=14, pady=(12, 4))
        self.step_lbl = ttk.Label(head, text="", style="Head.TLabel")
        self.step_lbl.pack(side="left")
        self.dots = ttk.Label(head, text="", style="Dim.TLabel")
        self.dots.pack(side="right")
        self.body = ttk.Frame(self)
        self.body.pack(fill="both", expand=True, padx=14, pady=6)
        nav = ttk.Frame(self)
        nav.pack(fill="x", padx=14, pady=(4, 12))
        self.msg = ttk.Label(nav, text="", style="Warn.TLabel", wraplength=560)
        self.msg.pack(side="left")
        self.next_b = ttk.Button(nav, text="Next  >", command=self.next, style="Accent.TButton")
        self.next_b.pack(side="right")
        self.back_b = ttk.Button(nav, text="<  Back", command=self.back)
        self.back_b.pack(side="right", padx=6)
        ttk.Button(nav, text="Cancel", command=self.destroy).pack(side="right", padx=6)
        self.show()

    def show(self):
        for w in self.body.winfo_children():
            w.destroy()
        self.msg.configure(text="")
        self.step_lbl.configure(text="Step %d of %d: %s" % (self.step + 1, len(self.STEPS), self.STEPS[self.step]))
        self.dots.configure(text="  ".join(("[%s]" if i == self.step else "%s") % s for i, s in enumerate(self.STEPS)))
        self.back_b.configure(state="normal" if self.step else "disabled")
        self.next_b.configure(text="Next  >" if self.step < len(self.STEPS) - 1 else "Add it")
        getattr(self, "s%d" % self.step)()

    def back(self):
        if self.step:
            self.step -= 1
            self.show()

    def next(self):
        err = self.validate_step()
        if err:
            self.msg.configure(text=err)
            return
        if self.step < len(self.STEPS) - 1:
            self.step += 1
            self.show()
        else:
            self.finish(False)

    def probs(self):
        k = self.kind
        p = list(IG.validate_item(k, self.it, self.app.items[k]["items"], self.app.behs[k], self.app.ibo7[k]))
        p += [(l, m) for l, n, m in IG.slot_problems(k, self.it["behavior"], self.research["slots"], self.app.behs[k], self.app.iknown[k])]
        return p

    def validate_step(self):
        if self.step == 0:
            if not self.it["name"].strip():
                return "Give it a name."
            if not self.it["desc"].strip():
                return "Write one line that says what it does."
        if self.step == 2:
            errs = [m for l, m in IG.validate_item(self.kind, self.it, self.app.items[self.kind]["items"], self.app.behs[self.kind],
                                                   self.app.ibo7[self.kind]) if l == "ERROR"]
            if errs:
                return errs[0]
        if self.step == 4:
            errs = [m for l, n, m in IG.slot_problems(self.kind, self.it["behavior"], self.research["slots"], self.app.behs[self.kind],
                                                      self.app.iknown[self.kind]) if l == "ERROR"]
            if errs:
                return errs[0]
        return None

    def s0(self):
        b = self.body
        ttk.Label(b, text="What is it called?", style="Big.TLabel").pack(anchor="w")
        nv = tk.StringVar(value="" if self.it["name"].startswith("New ") else self.it["name"])
        e = ttk.Entry(b, textvariable=nv, width=40, font=("Segoe UI", 13))
        e.pack(anchor="w", pady=(4, 14))
        e.focus_set()
        ttk.Label(b, text="One line that says what it does (players see this):", style="Big.TLabel").pack(anchor="w")
        dv = tk.StringVar(value=self.it["desc"])
        ttk.Entry(b, textvariable=dv, width=90).pack(anchor="w", pady=(4, 6))
        warn = ttk.Label(b, text="", style="Warn.TLabel", wraplength=800)
        warn.pack(anchor="w", pady=10)

        def upd(*a):
            self.it["name"], self.it["desc"] = nv.get(), dv.get()
            used = {x["id"] for x in self.app.items[self.kind]["items"]}
            base = IG.lua_id(nv.get()).strip("_") or "new_item"
            nid, k = base, 2
            while nid in used:
                nid = "%s_%d" % (base, k)
                k += 1
            self.it["id"] = nid
            self.research["id"], self.research["name"] = nid, nv.get()
            ws = [m for l, m in IG.validate_item(self.kind, self.it, self.app.items[self.kind]["items"], self.app.behs[self.kind],
                                                 self.app.ibo7[self.kind]) if "name" in m]
            warn.configure(text="\n".join(ws) or ("id in the game: " + nid if nv.get().strip() else ""))
        nv.trace_add("write", upd)
        dv.trace_add("write", upd)
        upd()

    def s1(self):
        ScrollFrame = HOST.ScrollFrame
        b = self.body
        ttk.Label(b, text="Which %s's game code should it use? It plays like that one, with your name, numbers and research."
                  % IG.KIND_WORD[self.kind], style="Big.TLabel", wraplength=850).pack(anchor="w", pady=(0, 6))
        bv = tk.IntVar(value=int(self.it["behavior"]))
        sf = ScrollFrame(b)
        sf.pack(fill="both", expand=True)

        def pick():
            n = bv.get()
            if n != self.it["behavior"]:
                self.it["behavior"] = n
                bb = self.app.behs[self.kind][n]
                self.it["img"] = bb.get("img") or self.it["img"]
                if self.kind == "field":
                    self.it["cd"] = int(bb.get("cd") or 60)
                if not self.touched:
                    self.research["slots"] = IG.research_template(self.kind, n, self.app.behs[self.kind])
        for n in sorted(self.app.behs[self.kind]):
            bb = self.app.behs[self.kind][n]
            f = ttk.Frame(sf.inner, style="Card.TFrame")
            f.pack(fill="x", pady=2)
            ttk.Radiobutton(f, text="%d. %s%s" % (n, bb["name"], "   (BO7 has this one itself)" if bb["bo7"] else ""), variable=bv,
                            value=n, command=pick, style="Card.TRadiobutton").pack(anchor="w")
            ttk.Label(f, text="     " + bb["desc"] + (("   - cooldown %s s" % bb["cd"]) if bb.get("cd") else ""),
                      style="CardDim.TLabel").pack(anchor="w")

    def s2(self):
        b = self.body
        ttk.Label(b, text="Numbers", style="Big.TLabel").pack(anchor="w")
        f = ttk.Frame(b)
        f.pack(anchor="w", pady=10)
        vs = {}
        r = 0
        if self.kind == "field":
            ttk.Label(f, text="Cooldown (seconds):").grid(row=r, column=0, sticky="w", pady=4)
            vs["cd"] = tk.StringVar(value=str(self.it.get("cd", 60)))
            ttk.Spinbox(f, from_=5, to=600, increment=5, textvariable=vs["cd"], width=8).grid(row=r, column=1, sticky="w", padx=6)
            r += 1
        ttk.Label(f, text="Strength, in percent of %s (100 = the same, 150 = half again, 75 = weaker):"
                  % self.app.behs[self.kind][self.it["behavior"]]["name"]).grid(row=r, column=0, columnspan=3, sticky="w", pady=(10, 4))
        r += 1
        st = dict(zip(IG.STRENGTH[self.kind], IG.strength_of(self.kind, self.it)))
        for k in IG.STRENGTH[self.kind]:
            ttk.Label(f, text=k.capitalize() + ":").grid(row=r, column=0, sticky="w", pady=2)
            vs[k] = tk.StringVar(value=str(st[k]))
            ttk.Spinbox(f, from_=10, to=500, increment=5, textvariable=vs[k], width=8).grid(row=r, column=1, sticky="w", padx=6)
            ttk.Label(f, text=IG.STRENGTH_PLAIN[k], style="Dim.TLabel").grid(row=r, column=2, sticky="w")
            r += 1

        def upd(*a):
            if "cd" in vs:
                c = fnum(vs["cd"].get())
                if c is not None:
                    self.it["cd"] = int(c)
            s = {}
            for k in IG.STRENGTH[self.kind]:
                v = fnum(vs[k].get())
                s[k] = int(v) if v is not None else 100
            if any(v != 100 for v in s.values()):
                self.it["strength"] = s
            else:
                self.it.pop("strength", None)
        for v in vs.values():
            v.trace_add("write", upd)

    def s3(self):
        b = self.body
        ttk.Label(b, text="Colour and picture", style="Big.TLabel").pack(anchor="w")
        row = ttk.Frame(b)
        row.pack(fill="x", pady=8)
        left = ttk.Frame(row)
        left.pack(side="left", anchor="n")
        self.sw = tk.Label(left, text="   colour   ", bg="#" + self.it["rgb"], width=16, height=2)
        self.sw.pack(anchor="w", pady=4)
        ttk.Button(left, text="Pick colour...", command=self.pick_colour).pack(anchor="w")
        self.sym_lbl = ttk.Label(left, text="Picture: " + self.it.get("icon_symbol", ""))
        self.sym_lbl.pack(anchor="w", pady=(14, 4))
        SymbolPicker = HOST.SymbolPicker
        ttk.Button(left, text="Pick picture...", command=lambda: SymbolPicker(self.app, "Pick the picture", self.set_sym)).pack(anchor="w")
        right = ttk.Frame(row)
        right.pack(side="left", padx=40)
        self.prev = tk.Label(right, text="drawing the preview...", bg="#1b1f27", fg="#9aa5b8", width=34, height=16)
        self.prev.pack()
        self.preview()

    def pick_colour(self):
        c = colorchooser.askcolor(color="#" + self.it["rgb"], parent=self)
        if c and c[1]:
            self.it["rgb"] = c[1].lstrip("#").lower()
            self.sw.configure(bg="#" + self.it["rgb"])
            self.preview()

    def set_sym(self, n):
        if n:
            self.it["icon_symbol"] = n
            self.sym_lbl.configure(text="Picture: " + n)
            self.preview()

    def preview(self):
        PREVIEW, load_png = HOST.PREVIEW, HOST.load_png
        out = os.path.join(PREVIEW, "iwiz_%d.png" % int(time.time() * 1000))

        def done(path):
            if not self.winfo_exists() or self.step != 3:
                return
            im = load_png(path)
            if im is not None:
                self.prev_img = im
                self.prev.configure(image=im, text="", width=im.width(), height=im.height())
        self.app.icon_preview(self.it.get("icon_symbol") or IG.FALLBACK_SYMBOL[self.kind], self.it["rgb"], out, done, kind=self.kind)

    def s4(self):
        b = self.body
        top = ttk.Frame(b)
        top.pack(fill="x")
        ttk.Label(top, text="Research: the 9 slots players unlock on the Augments page", style="Big.TLabel").pack(side="left")

        def refill():
            self.research["slots"] = IG.research_template(self.kind, self.it["behavior"], self.app.behs[self.kind])
            self.touched = False
            self.show()
        ttk.Button(top, text="Fill from the template again", command=refill).pack(side="right")
        grid = ttk.Frame(b)
        grid.pack(fill="both", expand=True, pady=6)
        probs = ttk.Label(b, text="", wraplength=850, justify="left")
        probs.pack(anchor="w")
        opts = self.app.item_res_options(self.kind, self.it, 1)
        labels = {g: l for g, l in opts}

        def upd():
            ps = IG.slot_problems(self.kind, self.it["behavior"], self.research["slots"], self.app.behs[self.kind], self.app.iknown[self.kind])
            probs.configure(text="\n".join(("PROBLEM: " if l == "ERROR" else "note: ") + m for l, n, m in ps) or "All 9 slots do something.",
                            style="Bad.TLabel" if any(l == "ERROR" for l, n, m in ps) else "Good.TLabel")
        for i, s in enumerate(sorted(self.research["slots"], key=lambda x: x["slot"])):
            f = ttk.LabelFrame(grid, text="Slot %d - %s" % (s["slot"], "EXTRA" if s["slot"] == 9 else s["kind"].upper()))
            f.grid(row=i // 3, column=i % 3, padx=4, pady=4, sticky="nsew")
            grid.columnconfigure(i % 3, weight=1)
            nv = tk.StringVar(value=s["name"])
            ttk.Entry(f, textvariable=nv, width=24).pack(fill="x", padx=4, pady=2)
            if s["slot"] != 9:
                ev = tk.StringVar(value=labels.get(s["gsc_effect"], s["gsc_effect"]))
                ttk.Combobox(f, textvariable=ev, values=[l for g, l in opts], state="readonly", width=34).pack(fill="x", padx=4, pady=2)
                vv = tk.StringVar(value=nice(s["value"]))
                r = ttk.Frame(f)
                r.pack(fill="x", padx=4)
                ttk.Label(r, text="value").pack(side="left")
                ttk.Entry(r, textvariable=vv, width=8).pack(side="left", padx=4)

                def ch(*a, s=s, ev=ev, vv=vv):
                    g = next((gg for gg, l in opts if l == ev.get()), s["gsc_effect"])
                    v = fnum(vv.get(), 0)
                    s.update({"gsc_effect": g, "value": int(v) if v == int(v) else v, "needs_gsc": g not in IG.GENERIC_PLAIN})
                    s["effect"] = IG.slot_text(self.kind, g, s["value"], self.app.behs[self.kind].get(self.it["behavior"]))
                    self.touched = True
                    upd()
                ev.trace_add("write", ch)
                vv.trace_add("write", ch)
            else:
                ttk.Label(f, text="Extra Slot: equip a 2nd Minor", style="Dim.TLabel").pack(anchor="w", padx=4)

            def chn(*a, s=s, nv=nv):
                s["name"] = nv.get()
                self.touched = True
                upd()
            nv.trace_add("write", chn)
        upd()

    def s5(self):
        b = self.body
        it = self.it
        bb = self.app.behs[self.kind][it["behavior"]]
        lines = ["Name:        %s   (id %s, %s %d)" % (it["name"], it["id"], IG.KIND_WORD[self.kind], it["n"]),
                 "Description: %s" % it["desc"],
                 "Works like:  %s (its game code)" % bb["name"],
                 ("Cooldown:    %s s" % it.get("cd")) if self.kind == "field" else "",
                 "Strength:    %s" % ", ".join("%s %d%%" % (k, v) for k, v in zip(IG.STRENGTH[self.kind], IG.strength_of(self.kind, it))),
                 "Colour:      #%s     Picture: %s" % (it["rgb"], it.get("icon_symbol")), "", "Research slots:"]
        for s in sorted(self.research["slots"], key=lambda x: x["slot"]):
            lines.append("  %d %-6s %-22s %s" % (s["slot"], s["kind"], s["name"], s["effect"]))
        t = tk.Text(b, height=18, bg="#242a35", fg="#e8edf5", font=("Consolas", 10), relief="flat")
        t.insert("1.0", "\n".join(x for x in lines if x is not None))
        t.configure(state="disabled")
        t.pack(fill="both", expand=True)
        ps = self.probs()
        ttk.Label(b, text="\n".join(("PROBLEM: " if l == "ERROR" else "note: ") + m for l, m in ps) or "No problems found.",
                  style="Bad.TLabel" if any(l == "ERROR" for l, m in ps) else "Good.TLabel", wraplength=850).pack(anchor="w", pady=6)
        ttk.Button(b, text="Add it + Save & Build now", style="Accent.TButton", command=lambda: self.finish(True)).pack(anchor="w")

    def finish(self, build):
        errs = [m for l, m in self.probs() if l == "ERROR"]
        if errs:
            self.msg.configure(text="Fix first: " + errs[0])
            return
        self.app.item_add(self.kind, self.it, self.research)
        self.destroy()
        if build:
            self.app.save_build()
