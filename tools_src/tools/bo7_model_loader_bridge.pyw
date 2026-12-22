"""Offline BO7 model-loader bridge preflight. It never installs or launches anything."""
from __future__ import annotations
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py)
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - tried again at the end of this file
        pass

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import sys
import tkinter as tk
from tkinter import filedialog
from zipfile import ZipFile

HERE = str(Path(__file__).resolve().parent)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import bw_port_ui as P  # noqa: E402
from bw_port_ui import Head, plain  # noqa: E402
import bw_ui as U  # noqa: E402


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
        root.app = self
        root.title("BO7 Model Loader Bridge — dry run")
        root.geometry("1060x%d" % min(740, root.winfo_screenheight() - 90))
        root.minsize(860, 620)
        root._bw_framed = True                      # it draws its own page head
        self.handoff = tk.StringVar()
        self.contract = tk.StringVar()
        self.report = None
        head = root._bw_bar = Head(root, "Model Loader Check", "A dry run: is this model package complete, and is there a documented way to load it into BO7? "
                                   "Nothing is installed or started.")
        head.pack(fill="x")
        U.watch_bo7(root, head)
        self.page = b = tk.Frame(root, bg=U.BG)
        b.pack(fill="both", expand=True, padx=26, pady=(10, 16))
        side = tk.Frame(b, bg=U.BG, width=282)
        side.pack(side="right", fill="y", padx=(16, 0))
        side.pack_propagate(False)
        left = tk.Frame(b, bg=U.BG)
        left.pack(side="left", fill="both", expand=True)

        for label, var, hint, need, cmd in (
                ("Model package", self.handoff, "The checked handoff ZIP from Map Maker", True, self.pick_handoff),
                ("Loader description", self.contract, "Optional: a .json that documents a real loader", False, self.pick_contract)):
            s = P.Slot(left, label, var, hint, need=need)
            s.browse = lambda _what, cmd=cmd: cmd()
            s.pack(fill="x", pady=(0, 8))
        self.hero = U.Hero(left, "Check the package", "", self.run)
        self.hero.pack(fill="x", pady=(0, 8))
        self.verdict = P.Verdict(left)
        self.verdict.pack(fill="x", pady=(0, 6))
        self.out = self.log = b.out = P.Out(left, "Report", "First every file of the package is compared with its checksum. Then the check looks for a documented "
                                            "loader that takes new models, materials and pictures without replacing the ones of the game.\n\n"
                                            "Without a loader description the answer is: blocked. With one it stays a dry run: only a test in "
                                            "the game proves that a model really loads.", height=5)
        self.out.pack(fill="both", expand=True)

        def group(title, *rows):
            p = U.Panel(side, title, pad=14)
            p.pack(fill="x", pady=(0, 10))
            for text, cmd in rows:
                last = U.Button(p.inside, text=text, kind="neutral", command=cmd)
                last.pack(fill="x", pady=2)
            return p.inside, last
        self.save_b = group("Package check", ("Save the check ...", self.save_report))[1]
        self.save_b.configure(state="disabled")
        group("Asset folder", ("What is missing? ...", self.audit_package), ("Loading order ...", self.runtime_plan),
              ("Compare two folders ...", self.compare_packages))
        L = U.look_of(root)
        self.live_server = None
        self.live_thread = None
        box = U.Panel(side, "Local bridge", pad=14)
        box.pack(fill="x")
        self.live_status = tk.StringVar(value="")
        self.live_light = tk.Label(box.inside, textvariable=self.live_status, bg=U.CARD, fg=U.DIM, font=L.font(9), justify="left", anchor="w", wraplength=244)
        self.live_light.pack(fill="x", pady=(0, 8))
        row = tk.Frame(box.inside, bg=U.CARD)
        row.pack(fill="x")
        self.start_b = U.Button(row, text="Start ...", kind="go", command=self.start_bridge)
        self.stop_b = U.Button(row, text="Stop", kind="danger", command=self.stop_bridge)
        for i, w in enumerate((self.start_b, self.stop_b)):
            w.grid(row=0, column=i, sticky="ew", padx=(0, 4) if not i else (4, 0))
            row.columnconfigure(i, weight=1, uniform="b")
        self._live("")
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.handoff.trace_add("write", lambda *_a: self._where())
        self._where()

    # ------------------------------------------------------------ helpers
    def _where(self):
        have = bool(self.handoff.get().strip())
        busy = getattr(self.page, "_bw_job", False)
        self.hero.set("Working ..." if busy else "Check the package", "dry run, reads only" if have else "choose the model package first", have and not busy)

    def job(self, what, work, done):
        """work() beside the window, then done(result) in it; a refusal is shown word for word"""
        def end(res, exc):
            self._where()
            if exc is not None:
                self.verdict.show("bad", what + ": refused", plain(exc))
                self.out.say(f"REFUSED {what}: {exc}")
            else:
                done(res)
        if P.run(self.page, lambda _say: work(), end):
            self.verdict.show("run", what + " ...", "Reads only.")
            self._where()
        else:
            self.verdict.show("run", "Something is still running", "Wait until it is done.")

    def show(self, title, lines, report):
        """a new report: a heading, the lines that matter, then every detail"""
        self.out.clear()
        self.out.say(title, "head")
        for text, kind in lines:
            self.out.say("  " + text, kind)
        self.out.say(json.dumps(report, indent=2), "dim")
        self.root.update_idletasks()
        self.out.text.yview("1.0")

    # ------------------------------------------------------- local bridge
    def _live(self, address):
        self.live_status.set("Runs on this PC only: " + address + "\nThe game is not connected." if address else
                             "Stopped. Shows the state of an asset folder to other tools on this PC. The game is never connected.")
        self.live_light.configure(fg=U.GOOD if address else U.DIM)
        self.start_b.configure(state="disabled" if address else "normal")
        self.stop_b.configure(state="normal" if address else "disabled")

    def start_bridge(self):
        if self.live_server is not None:
            return
        folder = filedialog.askdirectory(parent=self.root, title="Select asset package for local bridge")
        if not folder:
            return
        from threading import Thread
        try:
            from runtime_bridge import make_server
            self.live_server = make_server(folder, 0, poll_interval=5)
            self.live_thread = Thread(target=self.live_server.serve_forever, daemon=True)
            self.live_thread.start()
            address = f"http://127.0.0.1:{self.live_server.server_port}/status"
            self._live(address)
            self.verdict.show("good", "The local bridge runs", "Only this PC can reach it. The game is not connected.")
            self.out.say("Local bridge: " + address + " | Native game disconnected", "info")
        except (OSError, ValueError, ImportError) as exc:
            self.stop_bridge()
            self.verdict.show("bad", "The local bridge did not start", str(exc))

    def stop_bridge(self):
        if self.live_server is not None:
            if self.live_thread is not None and self.live_thread.is_alive():
                self.live_server.shutdown()
                self.live_thread.join()
            self.live_server.server_close()
            self.live_server = None
            self.live_thread = None
            self.verdict.show("info", "The local bridge is stopped", "Nothing reads the asset folder any more.")
        self._live("")

    def close(self):
        self.stop_bridge()
        self.root.destroy()

    # ------------------------------------------------------------ actions
    def pick_handoff(self):
        value = filedialog.askopenfilename(parent=self.root, title="Select validated offline handoff", filetypes=[("Offline handoff ZIP", "*.zip")])
        if value:
            self.handoff.set(value)

    def pick_contract(self):
        value = filedialog.askopenfilename(parent=self.root, title="Select a documented supported-loader capability file", filetypes=[("JSON", "*.json")])
        if value:
            self.contract.set(value)

    @staticmethod
    def _blockers(report):
        """'hero: missing dependency categories (model, skeleton)' out of every blocker the backend names"""
        out = []
        for b in report.get("blockers", []):
            more = ", ".join(map(str, b.get("details", [])))
            out.append((("%s: " % b["id"] if b.get("id") else "") + str(b.get("reason", "")).replace("_", " ") + (" (%s)" % more if more else ""), "warn"))
        return out

    def runtime_plan(self):
        folder = filedialog.askdirectory(parent=self.root, title="Select asset package")
        if not folder:
            return

        def work():
            from runtime_plan import build_plan
            return build_plan(folder)

        def done(report):
            steps = report["steps"]
            self.verdict.show("warn", f"{len(steps)} asset{'s'[:len(steps) != 1]} in loading order", "A plan on paper: there is no proven loader in BO7 that could run it.")
            self.show("LOADING ORDER " + Path(folder).name, [("%d  %s" % (i, s["id"]), "info") for i, s in enumerate(steps, 1)] + self._blockers(report), report)
        self.job("Loading order", work, done)

    def audit_package(self):
        folder = filedialog.askdirectory(parent=self.root, title="Select asset package folder")
        if not folder:
            return
        contract = self.contract.get().strip()

        def work():
            from asset_readiness import audit
            return audit(folder, validate_contract(contract) if contract else None)

        def done(report):
            rows = self._blockers(report)
            if rows:
                self.verdict.show("warn", f"{len(rows)} thing{'s'[:len(rows) != 1]} missing or not proven", "The report names them.")
            else:
                self.verdict.show("good", "Nothing is missing in this folder", "Not proof that BO7 loads it.")
            self.show("WHAT IS MISSING " + Path(folder).name, rows or [("Every needed part is there", "good")], report)
        self.job("Asset folder check", work, done)

    def compare_packages(self):
        left = filedialog.askdirectory(parent=self.root, title="Select first asset package")
        if not left:
            return
        right = filedialog.askdirectory(parent=self.root, title="Select second asset package")
        if not right:
            return

        def work():
            from asset_conflicts import compare
            return compare(left, right)

        def done(report):
            bad = [("Different in both: " + k, "bad") for k in report["conflicting_asset_ids"]] + \
                  [("Same file name, other contents: " + c["normalized_path"], "bad") for c in report["path_collisions"] if c["content_differs"]] + \
                  [("Same file name, other spelling: " + c["normalized_path"], "warn") for c in report["path_collisions"] if not c["content_differs"]]
            if report["portable_conflict_detected"]:
                self.verdict.show("bad", "These two clash", "Do not use both together. The report names the files.")
            else:
                self.verdict.show("good", "No clash between the two folders", "Files only: names inside the game and scripts were not compared.")
            self.show("COMPARED", bad + [(f"{len(report['identical_declared_assets'])} the same, {len(report['left_only'])} only in the first, "
                                          f"{len(report['right_only'])} only in the second", "info")], report)
        self.job("Compare", work, done)

    def run(self):
        path, contract = self.handoff.get().strip(), self.contract.get().strip() or None
        if not path:
            self.verdict.show("bad", "No package", "Select the validated handoff ZIP first.")
            return
        self.report = None
        self.save_b.configure(state="disabled")
        self.job("Check the package", lambda: inspect_handoff(path, contract), self._checked)

    def _checked(self, report):
        self.report = report
        self.save_b.configure(state="normal")
        if report["loader_contract"]["status"] == "not_found":
            self.verdict.show("warn", "Files are fine, but blocked: no known loader", "Our check of Kronos v1.42 found no documented way to load new world models. No game files changed.")
        else:
            self.verdict.show("warn", "Files are fine, a loader is described: dry run only", "A description is no proof that the game takes the model. No game files changed.")
        self.show("DRY RUN " + str(report["input"]), [(x, "good") for x in report["actions_performed"]] + [(x, "warn") for x in report["issues"]] +
                  [("Next: " + report["next_step"], "info")], report)

    def save_report(self):
        out = filedialog.asksaveasfilename(parent=self.root, title="Save loader preflight report", initialfile="bw_barrel_loader_preflight.json",
                                           defaultextension=".json", filetypes=[("JSON", "*.json")])
        if not out:
            return
        try:
            write_report(self.report, out)
            self.verdict.show("good", "Saved: " + Path(out).name, "No game files changed.")
        except OSError as exc:
            self.verdict.show("bad", "Not saved", str(exc))


if __name__ == "__main__":
    if len(sys.argv) > 1:
        cli()
    else:
        os.environ.pop("BW_UI", None)       # --classic: this window is only there in the new look
        U.install()
        root = tk.Tk()
        App(root)
        root.mainloop()
