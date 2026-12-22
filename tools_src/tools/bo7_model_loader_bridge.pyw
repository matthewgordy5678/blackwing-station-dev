"""Offline BO7 model-loader bridge preflight. It never installs or launches anything."""
from __future__ import annotations
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from zipfile import ZipFile


CONTRACT_KIND = "blackwing_supported_bo7_model_loader"
CONTRACT_VERSION = 1
REQUIRED_FEATURES = {
    "new_named_static_model",
    "custom_world_materials",
    "custom_world_images",
    "register_without_stock_replacement",
}


def read_json(z, name):
    try:
        return json.loads(z.read(name))
    except (KeyError, json.JSONDecodeError) as exc:
        raise ValueError(f"Missing or invalid {name}") from exc


def validate_contract(path):
    """Check a documented capability declaration; this does not execute its loader."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    missing = []
    if data.get("schema") != f"{CONTRACT_KIND}/{CONTRACT_VERSION}":
        missing.append("schema")
    for key in ("provider", "client_version", "game_build", "documentation"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            missing.append(key)
    if data.get("offline_only") is not True:
        missing.append("offline_only=true")
    features = set(data.get("features", []))
    missing.extend(sorted(REQUIRED_FEATURES - features))
    formats = data.get("accepted_formats")
    if not isinstance(formats, list) or not any(isinstance(x, str) and x.strip() for x in formats):
        missing.append("accepted_formats")
    if missing:
        raise ValueError("Loader declaration is incomplete: " + ", ".join(missing))
    return data


def inspect_handoff(path, contract_path=None):
    path = Path(path).resolve(strict=True)
    report = {
        "schema": "blackwing_bo7_loader_bridge_report/1",
        "status": "blocked_no_supported_loader_contract",
        "input": path.name,
        "offline_only": True,
        "actions_performed": [],
        "issues": [],
        "next_step": "Obtain a version-matched, documented Kronos/BO7 interface that loads new named world models, custom materials and images without replacing stock assets.",
    }
    with ZipFile(path) as z:
        names = z.namelist()
        if len(names) != len(set(names)):
            raise ValueError("Input handoff has duplicate ZIP paths")
        for name in names:
            p = PurePosixPath(name)
            if p.is_absolute() or ".." in p.parts or "\\" in name:
                raise ValueError(f"Unsafe ZIP path: {name}")
        manifest = read_json(z, "validated_manifest.json")
        if manifest.get("status") != "offline_only_not_loadable_by_bo7":
            raise ValueError("Input is not a validated offline-only handoff")
        declared = manifest.get("files", {})
        if not declared:
            raise ValueError("Handoff manifest has no file inventory")
        for name, expected in declared.items():
            if name not in names:
                raise ValueError(f"Manifest file is missing: {name}")
            payload = z.read(name)
            actual = {"size": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}
            if actual != expected:
                raise ValueError(f"Handoff hash mismatch: {name}")
        report["actions_performed"].append(f"Verified {len(declared)} handoff member hashes")
        report["map"] = manifest.get("project")
        report["room_models"] = manifest.get("rooms")
        report["environment_source"] = manifest.get("environment")
        report["navigation"] = {
            "compiled_for_bo7": manifest.get("compiled_navigation", False),
            "source_summary": manifest.get("navigation", {}).get("status", "unknown"),
        }
        barrel_name = "checks/barrel_stream_experiment.json"
        if barrel_name in names:
            barrel = read_json(z, barrel_name)
            if (barrel.get("status") != "offline_stream_fields_roundtripped_not_loadable_by_bo7"
                    or barrel.get("source_model") != "zm_outbreak_autumn_barrel"
                    or barrel.get("triangles") != 512
                    or barrel.get("base_color_textures") != 2):
                raise ValueError("bw_barrel stream evidence did not pass its offline contract")
            report["candidate"] = {
                "asset_name_requested": "bw_barrel",
                "source_model": barrel["source_model"],
                "triangles": barrel["triangles"],
                "base_color_textures": barrel["base_color_textures"],
                "offline_stream_roundtrip": True,
                "native_bo7_package": False,
                "loader_registered": False,
                "source_texture_bytes_verified": barrel.get("source_texture_bytes_verified_against_glb") is True,
                "stock_field_map": barrel.get("stock_field_map", {}).get("status", "not supplied"),
                "stock_material_reference": barrel.get("stock_two_material_reference", {}).get("status", "not supplied"),
                "native_trace": barrel.get("native_two_material_trace", {}).get("status", "not supplied"),
            }
        else:
            report["issues"].append("No bw_barrel offline stream evidence is present in this handoff.")
        if contract_path:
            contract = validate_contract(contract_path)
            report["loader_contract"] = {
                "status": "documented_capabilities_present_adapter_still_unbuilt",
                "provider": contract["provider"],
                "client_version": contract["client_version"],
                "game_build": contract["game_build"],
                "accepted_formats": contract["accepted_formats"],
                "features": sorted(set(contract["features"])),
                "documentation": contract["documentation"],
            }
            report["issues"].append("A capability declaration is not proof that the supplied barrel package is accepted or renders in game.")
            report["status"] = "contract_found_dry_run_only"
            report["next_step"] = "Implement a format-specific adapter against the cited supported interface, then hand its package to the main PC tester. This bridge will not write to the game folder."
        else:
            report["loader_contract"] = {"status": "not_found", "required_features": sorted(REQUIRED_FEATURES)}
            report["issues"].append("The offline writer bundle is not a native BO7 package; Kronos v1.42 exposes no documented world-model/material loader in the local capability audit.")
        report["runtime_result"] = "not_tested_no_game_launched"
        report["game_files_modified"] = False
    return report


def write_report(report, out):
    out = Path(out)
    if out.exists():
        raise FileExistsError(f"Refusing to overwrite: {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return out


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("handoff", type=Path)
    parser.add_argument("--contract", type=Path, help="optional documented supported loader capability JSON")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = inspect_handoff(args.handoff, args.contract)
        out = write_report(report, args.out)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        parser.exit(1, f"Loader bridge preflight failed: {exc}\n")
    print(f"{report['status']}: {out}; no game files changed")


class App:
    def __init__(self, root):
        self.root = root
        root.title("BO7 Model Loader Bridge — dry run")
        root.geometry("720x500")
        root.minsize(620, 420)
        self.handoff = tk.StringVar()
        self.contract = tk.StringVar()
        ttk.Label(root, text="Offline loader bridge preflight", font=("Segoe UI", 15, "bold")).pack(anchor="w", padx=16, pady=(16, 4))
        ttk.Label(root, text="Checks the validated Harvest handoff and looks for a documented BO7 model-loader contract. It never installs or launches anything.", wraplength=670).pack(anchor="w", padx=16, pady=(0, 12))
        self._picker(root, "Validated handoff ZIP", self.handoff, self.pick_handoff)
        self._picker(root, "Optional supported-loader contract JSON", self.contract, self.pick_contract)
        row = ttk.Frame(root); row.pack(fill="x", padx=16, pady=10)
        ttk.Button(row, text="Run dry-run preflight", command=self.run).pack(side="left")
        ttk.Button(row, text="Audit asset package", command=self.audit_package).pack(side="left", padx=5)
        ttk.Button(row, text="Runtime plan", command=self.runtime_plan).pack(side="left", padx=5)
        ttk.Button(row, text="Compare packages", command=self.compare_packages).pack(side="left", padx=5)
        live = ttk.Frame(root); live.pack(fill="x", padx=16, pady=5)
        self.live_server = None
        self.live_thread = None
        self.live_status = tk.StringVar(value="Local bridge stopped; native game disconnected")
        ttk.Button(live, text="Start local bridge", command=self.start_bridge).pack(side="left")
        ttk.Button(live, text="Stop bridge", command=self.stop_bridge).pack(side="left", padx=5)
        ttk.Label(root, textvariable=self.live_status, wraplength=680).pack(anchor="w", padx=16)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.log = tk.Text(root, height=15, wrap="word", state="disabled")
        self.log.pack(fill="both", expand=True, padx=16, pady=(0, 16))

    def start_bridge(self):
        if self.live_server is not None:
            return
        folder = filedialog.askdirectory(parent=self.root, title="Select asset package for local bridge")
        if not folder:
            return
        from runtime_bridge import make_server
        from threading import Thread
        try:
            self.live_server = make_server(folder, 0, poll_interval=5)
            self.live_thread = Thread(target=self.live_server.serve_forever, daemon=True)
            self.live_thread.start()
            self.live_status.set(f"Local bridge: http://127.0.0.1:{self.live_server.server_port}/status | Native game disconnected")
        except OSError as exc:
            self.stop_bridge()
            messagebox.showerror("Local bridge", str(exc))

    def stop_bridge(self):
        if self.live_server is not None:
            if self.live_thread is not None and self.live_thread.is_alive():
                self.live_server.shutdown()
                self.live_thread.join()
            self.live_server.server_close()
            self.live_server = None
            self.live_thread = None
        self.live_status.set("Local bridge stopped; native game disconnected")

    def close(self):
        self.stop_bridge()
        self.root.destroy()

    def _picker(self, root, label, var, callback):
        row = ttk.Frame(root); row.pack(fill="x", padx=16, pady=5)
        ttk.Label(row, text=label, width=35).pack(side="left")
        ttk.Entry(row, textvariable=var).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Browse…", command=callback).pack(side="left", padx=(6, 0))

    def pick_handoff(self):
        value = filedialog.askopenfilename(parent=self.root, title="Select validated offline handoff", filetypes=[("Offline handoff ZIP", "*.zip")])
        if value: self.handoff.set(value)

    def pick_contract(self):
        value = filedialog.askopenfilename(parent=self.root, title="Select a documented supported-loader capability file", filetypes=[("JSON", "*.json")])
        if value: self.contract.set(value)

    def runtime_plan(self):
        from runtime_plan import build_plan
        folder = filedialog.askdirectory(title="Select asset package")
        if not folder:
            return
        try:
            report = build_plan(folder)
            self.log.configure(state="normal"); self.log.delete("1.0", "end"); self.log.insert("1.0", json.dumps(report, indent=2)); self.log.configure(state="disabled")
        except Exception as exc:
            messagebox.showerror("Runtime plan", str(exc))

    def audit_package(self):
        from asset_readiness import audit
        folder = filedialog.askdirectory(parent=self.root, title="Select asset package folder")
        if not folder: return
        try:
            report = audit(folder, validate_contract(self.contract.get()) if self.contract.get() else None)
            self.log.configure(state="normal"); self.log.delete("1.0", "end"); self.log.insert("1.0", json.dumps(report, indent=2)); self.log.configure(state="disabled")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            messagebox.showerror("Asset audit", str(exc))

    def compare_packages(self):
        from asset_conflicts import compare
        left = filedialog.askdirectory(parent=self.root, title="Select first asset package")
        if not left: return
        right = filedialog.askdirectory(parent=self.root, title="Select second asset package")
        if not right: return
        try:
            report = compare(left, right)
            self.log.configure(state="normal"); self.log.delete("1.0", "end"); self.log.insert("1.0", json.dumps(report, indent=2)); self.log.configure(state="disabled")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            messagebox.showerror("Package comparison", str(exc))

    def run(self):
        try:
            if not self.handoff.get():
                raise ValueError("Select the validated handoff ZIP first")
            report = inspect_handoff(self.handoff.get(), self.contract.get() or None)
            out = filedialog.asksaveasfilename(parent=self.root, title="Save loader preflight report", initialfile="bw_barrel_loader_preflight.json", defaultextension=".json", filetypes=[("JSON", "*.json")])
            if not out: return
            write_report(report, out)
            summary = json.dumps(report, indent=2)
            self.log.configure(state="normal"); self.log.delete("1.0", "end"); self.log.insert("1.0", summary); self.log.configure(state="disabled")
            messagebox.showinfo("Loader preflight", f"{report['status']}\n\nReport saved. No game files changed.")
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            messagebox.showerror("Loader preflight", str(exc))


if __name__ == "__main__":
    if len(__import__("sys").argv) > 1:
        cli()
    else:
        root = tk.Tk()
        App(root)
        root.mainloop()
