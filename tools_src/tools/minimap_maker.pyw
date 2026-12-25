"""Blackwing Minimap Maker: build & theme BO7 Tactical / Star Wars Holo minimaps for every own or imported map.

Hosted inside Blackwing Map Studio (tools/bw_map_studio.pyw) or runnable standalone:
  py -3.12 tools/minimap_maker.pyw
"""
import os
import subprocess
import sys
import tkinter as tk
from tkinter import ttk, messagebox

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
OWN_ROOT = r"E:\zm_bo7_custom_ff\_own"
LIVE_MINI_LUA = r"H:\BO7 Kronos\cod25\kronos\mods\blackwing_own_maps\lua\blackwing_own_minimap_post.lua"

STAR_WARS_MAPS = {"zm_battlefront_outbreak", "zm_battlefront_mustafar"}


def list_own_maps():
    if not os.path.isdir(OWN_ROOT):
        return []
    out = []
    for name in sorted(os.listdir(OWN_ROOT)):
        d = os.path.join(OWN_ROOT, name)
        if os.path.isfile(os.path.join(d, "recipe.json")):
            out.append(name)
    return out


class App(ttk.Frame):
    def __init__(self, root):
        super().__init__(root, padding=12)
        self.root = root
        self.pack(fill="both", expand=True)
        ttk.Label(self, text="Minimap Maker — BO7 Tactical & Star Wars Holo", font=("Segoe UI", 13, "bold")).pack(anchor="w")
        ttk.Label(self, text="Rebuild own-map minimap PNGs (tools/own_map_mini.py) and configure BO7 Tactical / Star Wars Holo HUD theme.").pack(anchor="w", pady=(2, 10))

        row = ttk.Frame(self)
        row.pack(fill="x", pady=4)
        ttk.Label(row, text="Own Map:").pack(side="left")
        self.maps = list_own_maps() or ["zm_battlefront_outbreak", "zm_battlefront_mustafar", "zm_prototype", "zm_factory", "zm_theater", "zm_harvest_feast"]
        self.map_var = tk.StringVar(value=self.maps[0])
        ttk.Combobox(row, textvariable=self.map_var, values=self.maps, state="readonly", width=32).pack(side="left", padx=8)

        ttk.Label(row, text="Theme:").pack(side="left", padx=(12, 4))
        self.theme_var = tk.StringVar(value="auto")
        ttk.Combobox(row, textvariable=self.theme_var, values=["auto", "bo7", "starwars"], state="readonly", width=12).pack(side="left")

        btns = ttk.Frame(self)
        btns.pack(fill="x", pady=8)
        ttk.Button(btns, text="Rebuild Selected Minimap PNG", command=self.rebuild_one).pack(side="left", padx=(0, 8))
        ttk.Button(btns, text="Render Blackwing Station (Star Wars Holo)", command=self.rebuild_station_sw).pack(side="left", padx=(0, 8))
        ttk.Button(btns, text="Rebuild All Own Minimaps", command=self.rebuild_all).pack(side="left", padx=(0, 8))
        ttk.Button(btns, text="Check Live Minimap Lua", command=self.check_lua).pack(side="left")

        self.log = tk.Text(self, height=16, wrap="word", bg="#0b1019", fg="#e6eef8", font=("Consolas", 9))
        self.log.pack(fill="both", expand=True, pady=(6, 0))
        self.write("Ready. In-game dvar overrides: bw_om_theme auto|bo7|starwars, bw_om_size 308, bw_om_zoom <n>, F10 = small/big/off.\n")

    def write(self, msg):
        self.log.insert("end", msg)
        self.log.see("end")

    def _run_mini(self, names):
        script = os.path.join(HERE, "own_map_mini.py")
        cmd = [sys.executable, script] + list(names)
        self.write(f"> {' '.join(cmd)}\n")
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, cwd=REPO)
            if r.stdout:
                self.write(r.stdout)
            if r.stderr:
                self.write(r.stderr)
            self.write(f"Exit code: {r.returncode}\n\n")
        except Exception as e:
            messagebox.showerror("Minimap Maker", str(e))

    def rebuild_one(self):
        self._run_mini([self.map_var.get()])

    def rebuild_station_sw(self):
        script = os.path.join(REPO, "staged", "blackwing_minimap_upgrade_1225", "build_station_mini.py")
        cmd = [sys.executable, script]
        self.write(f"> {' '.join(cmd)}\n")
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, cwd=REPO)
            if r.stdout:
                self.write(r.stdout)
            if r.stderr:
                self.write(r.stderr)
            self.write(f"Exit code: {r.returncode}\n\n")
        except Exception as e:
            messagebox.showerror("Minimap Maker", str(e))

    def rebuild_all(self):
        script = os.path.join(HERE, "own_map_mini_topdown.py")
        cmd = [sys.executable, script, "--all"]
        self.write(f"> {' '.join(cmd)}\n")
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, cwd=REPO)
            if r.stdout:
                self.write(r.stdout)
            if r.stderr:
                self.write(r.stderr)
            self.write(f"Exit code: {r.returncode}\n\n")
        except Exception as e:
            messagebox.showerror("Minimap Maker", str(e))

    def check_lua(self):
        if not os.path.isfile(LIVE_MINI_LUA):
            self.write(f"Live minimap Lua not found at {LIVE_MINI_LUA}\n")
            return
        self.write(f"Live minimap Lua present: {LIVE_MINI_LUA} ({os.path.getsize(LIVE_MINI_LUA)} bytes)\n")


def main():
    root = tk.Tk()
    root.title("Blackwing Minimap Maker")
    root.geometry("760x480")
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
