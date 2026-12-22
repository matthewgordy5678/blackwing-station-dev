"""Build a checked offline BO3 world-asset conversion bundle; no BO7 package is written."""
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
import os
from pathlib import Path
import queue
import re
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_STORED

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bw_paths  # noqa: E402


def python_cmd():
    for candidate in bw_paths.python312_candidates(isolated=True):
        probe = subprocess.run(candidate + ["-c", "import numpy, PIL"], capture_output=True, text=True)
        if probe.returncode == 0:
            return candidate + ["-B"]
    if not getattr(sys, "frozen", False):
        exe = sys.executable[:-1] if sys.executable.lower().endswith("pythonw.exe") else sys.executable
        probe = subprocess.run([exe, "-c", "import numpy, PIL"], capture_output=True, text=True)
        if probe.returncode == 0:
            return [exe, "-B"]
    raise RuntimeError("Python 3.12 from Blackwing paths is not configured")


def digest_file(path):
    sha = hashlib.sha256()
    size = 0
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            size += len(block)
            sha.update(block)
    return {"bytes": size, "sha256": sha.hexdigest()}


def run_tool(args, log):
    cmd = python_cmd() + [str(HERE / args[0]), *map(str, args[1:])]
    log("$ " + subprocess.list2cmdline(cmd))
    proc = subprocess.Popen(cmd, cwd=str(HERE.parent), stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                            bufsize=1, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert proc.stdout is not None
    for line in proc.stdout:
        log(line.rstrip())
    code = proc.wait()
    if code:
        raise RuntimeError(f"{args[0]} exited with code {code}")


def convert(project_path, output_zip, log=print, bo3_usermap=None):
    project_path = Path(project_path).resolve(strict=True)
    output_zip = Path(output_zip).resolve()
    usermap_path = None
    if bo3_usermap:
        usermap_path = Path(bo3_usermap).resolve(strict=True)
        if not usermap_path.is_dir():
            raise ValueError("The optional BO3 usermap input must be a folder")
        zone_path = usermap_path / "zone" if (usermap_path / "zone").is_dir() else usermap_path
        if not any(zone_path.glob("*.ff")) or not any(zone_path.glob("*.xpak")):
            raise ValueError(f"The selected folder must contain at least one .ff and one .xpak: {zone_path}")
    if output_zip.exists():
        raise FileExistsError(f"Choose a new output filename; refusing to overwrite {output_zip}")
    if not output_zip.parent.is_dir():
        raise FileNotFoundError(f"Output folder does not exist: {output_zip.parent}")
    project_bytes = project_path.read_bytes()
    project = json.loads(project_bytes)
    if not isinstance(project, dict) or not isinstance(project.get("map"), str):
        raise ValueError("Choose a saved Blackwing Map Maker project JSON")
    if project_path.read_bytes() != project_bytes:
        raise ValueError("Map project changed while it was read")

    with tempfile.TemporaryDirectory(prefix="bw-offline-convert-", dir=output_zip.parent) as temp:
        work = Path(temp)
        art = work / "visual_bundle"
        models = art / "bw_models"
        staged = work / "conversion.zip"
        log(f"Converting {project['map']} into an offline intermediate bundle.")
        run_tool(["visual_bundle.py", "export", str(project_path), "--out", str(art)], log)
        if project_path.read_bytes() != project_bytes:
            raise ValueError("Map project changed during export; no output ZIP was created")

        visual_manifest = json.loads((art / "manifest.json").read_text(encoding="utf-8"))
        totals = visual_manifest.get("totals", {})
        if not totals.get("rooms") or totals.get("textures_missing", 0):
            raise ValueError("Visual export has no rooms or missing textures; review its manifest")
        if project.get("map") != visual_manifest.get("project"):
            raise ValueError("Visual export project identity does not match the input")

        run_tool(["model_convert.py", "convert", str(art / "manifest.json"), "--no-dds", "--out", str(models)], log)
        check_log = []
        run_tool(["model_bundle_check.py", "check", str(models)], check_log.append)
        check_text = "\n".join(check_log)
        match = re.search(r"^model_bundle_check: (\d+) model\(s\) checked \((\d+) ok, (\d+) bad\), (\d+) warning\(s\)$", check_text, re.I | re.M)
        if not match:
            log(check_text)
            raise ValueError("Model bundle checker did not produce a recognized summary")
        checked, good, bad, warnings = map(int, match.groups())
        if checked != totals["rooms"] or good != checked or bad:
            log(check_text)
            raise ValueError(f"Model bundle validation failed ({good}/{checked} OK, {bad} bad)")
        if re.search(r"UVs damaged|uv_flattened", check_text, re.I):
            raise ValueError("Model bundle checker reports damaged UVs")

        payloads = {}
        for base, _dirs, names in os.walk(art):
            for name in names:
                path = Path(base) / name
                rel = path.relative_to(work).as_posix()
                payloads[rel] = path
        payloads["source/map_project.json"] = project_path
        payloads["checks/model_bundle_check.txt"] = work / "model_bundle_check.txt"
        (work / "model_bundle_check.txt").write_text(check_text + "\n", encoding="utf-8")

        # Hina's public progress describes a BOIII -> MW2019 -> BO7 route, but
        # its accepted source/output formats are not public. Attach only a
        # checksum inventory of the user's original BO3 archives; never copy
        # multi-GB .ff/.xpak files into this handoff ZIP.
        candidate = None
        if usermap_path:
            candidate_path = work / "bo3_fastfile_candidate.json"
            import prepare_hina_input  # noqa: PLC0415 - share Map Maker's exact inventory logic
            candidate = prepare_hina_input.build(
                usermap_path, candidate_path, project_key=project.get("map"), host=project.get("bo7map"))
            payloads["zonetool/bo3_fastfile_candidate.json"] = candidate_path
            log("Indexed original BO3 .ff/.xpak candidates by name and SHA-256; archives remain in place.")
        else:
            log("No BO3 usermap folder selected; ZoneTool fastfile inventory is not attached.")

        route = {
            "schema": "blackwing_zonetool_route_readiness/1",
            "status": "source_handoff_prepared_target_contract_unavailable",
            "route_reported_publicly": ["Black Ops III (T7)", "MW2019 (IW8) intermediate", "BO7 Zombies (SAT)"],
            "project": project.get("map"),
            "bo7_host_reference": project.get("bo7map"),
            "offline_export": {
                "room_models": checked,
                "source_triangles": totals.get("triangles"),
                "source_textures": totals.get("textures"),
                "model_bundle_ok": good == checked and bad == 0,
                "converter_bundle_is_mw2019_input": False,
                "note": "Blackwing bw_model/Cast/GLB-derived files are source handoff data, not a claimed IW8 or BO7 format.",
            },
            "bo3_fastfile_inventory": {
                "attached": candidate is not None,
                "manifest_member": "zonetool/bo3_fastfile_candidate.json" if candidate is not None else None,
                "source_archives_copied": False,
                "candidate_pair_count": len(candidate.get("same_stem_pair_candidates", [])) if candidate else 0,
                "pairing_verified_by_zone_tool": False,
            },
            "reported_features_not_independently_verified": [
                "BOIII map conversion through an MW2019 intermediate toward BO7",
                "BOIII asset/effect conversion and environment/lighting work",
                "sound conversion through MW2019",
            ],
            "blocked_or_unknown": [
                "BO7 ZoneTool executable/release and versioned input contract",
                "accepted BOIII .ff/.xpak pair and required source build",
                "whether MW2019 must be installed/owned and exact intermediate requirements",
                "native BO7 package output and supported runtime loading contract",
                "in-game rendering, collision, lighting, fog, skybox, and imported zombie navigation",
            ],
            "public_evidence": [
                "https://x.com/hinatyu/status/2120093109866619189",
                "https://www.nitter.cf/hinatyu",
            ],
            "privacy": "Contains paths and hashes for proprietary source archives when inventory is attached. Keep this ZIP local/private.",
        }
        route_path = work / "zonetool_route_readiness.json"
        route_path.write_text(json.dumps(route, indent=2) + "\n", encoding="utf-8")
        payloads["zonetool/route_readiness.json"] = route_path
        route_note = (
            "HINA ZONETOOL ROUTE HANDOFF\n\n"
            "This handoff groups Blackwing's checked offline conversion with an optional inventory of the original BO3 usermap archives. "
            "Public progress describes BOIII -> MW2019 -> BO7 Zombies, but the BO7 ZoneTool release and its accepted formats are not included.\n\n"
            "The bw_model and Cast outputs are NOT asserted to be IW8/MW2019 assets. The .ff/.xpak inventory records local paths, sizes, "
            "and SHA-256 only; the archive files themselves are not copied. Same-stem names are candidates, not verified pairings.\n\n"
            "This is useful preparation for checking against a future released tool. It does NOT create an MW2019 fastfile, BO7 zone/XSUB, "
            "or loadable BO7 mod. Exact commands, versions, model/material conversion, and runtime loading remain unknown.\n"
            "Contains private map/source references. Keep the ZIP local.\n"
        )
        (work / "README_ZONETOOL_ROUTE.txt").write_text(route_note, encoding="utf-8")
        payloads["zonetool/README_ZONETOOL_ROUTE.txt"] = work / "README_ZONETOOL_ROUTE.txt"

        report = {
            "format": "blackwing_bo3_to_bo7_offline_conversion",
            "version": 1,
            "status": "converted_and_checked_offline_intermediate_not_loadable_by_bo7",
            "project": project["map"],
            "host_map": project.get("bo7map"),
            "rooms": checked,
            "source_triangles": totals.get("triangles"),
            "source_textures": totals.get("textures"),
            "model_check": {"models": checked, "ok": good, "bad": bad, "warnings": warnings},
            "dds_generated": False,
            "cast_sidecars_generated": True,
            "included": ["room geometry", "materials", "linked source textures", "BO7-shaped offline mesh LODs",
                         "collision box estimates", "Cast copies", "project and verification metadata"],
            "not_done": ["native BO7 XModel/material/image records", "versioned XSUB/zone package",
                         "supported BO7 model registration", "in-game rendering/collision/navmesh test"],
            "private_source_data": True,
            "zonetool_route_handoff": {
                "status": route["status"],
                "route": route["route_reported_publicly"],
                "bo3_fastfile_inventory_attached": candidate is not None,
                "bo3_fastfile_candidate_pairs": route["bo3_fastfile_inventory"]["candidate_pair_count"],
                "native_or_loadable_by_bo7": False,
                "manifest_member": "zonetool/route_readiness.json",
            },
            "files": {},
        }
        readme = (
            "BLACKWING BO3-TO-BO7 OFFLINE CONVERSION\n\n"
            "This ZIP contains converted offline intermediates for future supported BO7 tooling. It is NOT a BO7 model, "
            "native package, XSUB, zone, or loadable mod.\n"
            "It does not include a runtime loader and cannot make these models appear in a BO7 match.\n"
            "DDS output was omitted because BO7 texture compression settings are not verified. PNG sources and packed "
            "offline material data are retained.\n"
            "The collision boxes are converter estimates; navigation is not compiled.\n"
            "The zonetool/ folder records a reported Hina conversion route and optional BO3 archive fingerprints. It does not "
            "contain Hina ZoneTool or prove that the input is accepted.\n"
            "Contains game source artwork and private path/hash metadata. Keep the ZIP private.\n"
        ).encode("utf-8")
        payloads["README_OFFLINE_ONLY.txt"] = work / "README_OFFLINE_ONLY.txt"
        (work / "README_OFFLINE_ONLY.txt").write_bytes(readme)

        for name, path in payloads.items():
            report["files"][name] = digest_file(path)
        manifest_path = work / "conversion_manifest.json"
        manifest_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        payloads["conversion_manifest.json"] = work / "conversion_manifest.json"

        with ZipFile(staged, "x", compression=ZIP_DEFLATED) as archive:
            for name, path in sorted(payloads.items()):
                method = ZIP_STORED if path.suffix.lower() in {".png", ".bin", ".dds", ".exr"} else ZIP_DEFLATED
                archive.write(path, name, compress_type=method)
        with ZipFile(staged) as archive:
            if archive.testzip() is not None:
                raise ValueError("ZIP integrity check failed")
            archived_report = json.loads(archive.read("conversion_manifest.json"))
            for name, expected in archived_report["files"].items():
                raw = archive.read(name)
                actual = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
                if actual != expected:
                    raise ValueError(f"ZIP checksum mismatch: {name}")
            if len(archived_report["files"]) != len(payloads) - 1:
                raise ValueError("Conversion manifest file count does not match ZIP payload count")
        staged.rename(output_zip)
        log(f"Created {output_zip}")
        log(f"{checked} models checked; {warnings} advisory warnings; {totals['textures']} source textures.")
        log("ZoneTool route handoff included; target format remains unpublished. OFFLINE INTERMEDIATE ONLY — not loadable by BO7.")
        return report


class App:
    def __init__(self, root):
        self.root = root
        root.title("BO3 → BO7 Offline Converter")
        root.geometry("760x560")
        root.minsize(650, 440)
        self.project = tk.StringVar()
        self.output = tk.StringVar()
        self.usermap = tk.StringVar()
        self.events = queue.Queue()
        ttk.Label(root, text="BO3 → BO7 Offline Converter", font=("Segoe UI", 16, "bold")).pack(anchor="w", padx=16, pady=(14, 5))
        ttk.Label(root, text="Exports checked BO3 map assets and can add a hashed .ff/.xpak inventory for Hina's reported BOIII → MW2019 → BO7 route. The target format is unreleased; this does not create a BO7-loadable package.", wraplength=720).pack(anchor="w", padx=16, pady=(0, 10))
        self._picker("Saved Map Maker project", self.project, self.pick_project)
        self._picker("Optional BO3 usermap folder", self.usermap, self.pick_usermap)
        self._picker("New output ZIP", self.output, self.pick_output)
        bar = ttk.Frame(root); bar.pack(fill="x", padx=16, pady=8)
        self.button = ttk.Button(bar, text="Convert and validate", command=self.start)
        self.button.pack(side="left")
        ttk.Label(bar, text="Offline only · no game changes").pack(side="left", padx=12)
        self.log = tk.Text(root, wrap="word", state="disabled")
        self.log.pack(fill="both", expand=True, padx=16, pady=(0, 16))
        self.root.after(100, self.poll)

    def _picker(self, label, var, callback):
        row = ttk.Frame(self.root); row.pack(fill="x", padx=16, pady=5)
        ttk.Label(row, text=label, width=24).pack(side="left")
        ttk.Entry(row, textvariable=var).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Browse…", command=callback).pack(side="left", padx=(6, 0))

    def pick_project(self):
        value = filedialog.askopenfilename(parent=self.root, title="Choose a saved Map Maker project", filetypes=[("Project JSON", "*.json")])
        if value:
            self.project.set(value)
            stem = Path(value).stem
            self.output.set(str(Path(value).parent / f"{stem}_offline_conversion.zip"))

    def pick_output(self):
        value = filedialog.asksaveasfilename(parent=self.root, title="Save new offline conversion ZIP", initialfile="map_offline_conversion.zip", defaultextension=".zip", filetypes=[("Offline conversion ZIP", "*.zip")])
        if value: self.output.set(value)

    def pick_usermap(self):
        value = filedialog.askdirectory(parent=self.root, title="Choose the BO3 usermap folder containing zone\\*.ff and zone\\*.xpak")
        if value:
            self.usermap.set(value)

    def start(self):
        src, out = self.project.get(), self.output.get()
        if not src or not out:
            messagebox.showerror("Converter", "Choose a project and a new output ZIP.")
            return
        if Path(out).exists():
            messagebox.showerror("Converter", "Choose a new filename. Existing output is never replaced.")
            return
        self.button.configure(state="disabled")
        self.write_log("Starting offline conversion…")
        def log(line): self.events.put(("log", line))
        def worker():
            try:
                report = convert(src, out, log, self.usermap.get().strip() or None)
                self.events.put(("done", report))
            except Exception as exc:
                self.events.put(("error", str(exc)))
        threading.Thread(target=worker, daemon=True).start()

    def write_log(self, text):
        self.log.configure(state="normal"); self.log.insert("end", text + "\n"); self.log.see("end"); self.log.configure(state="disabled")

    def poll(self):
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == "log": self.write_log(value)
                elif kind == "error":
                    self.button.configure(state="normal")
                    self.write_log("ERROR: " + value)
                    messagebox.showerror("Converter", value)
                else:
                    self.button.configure(state="normal")
                    self.write_log("Conversion complete. ZoneTool handoff metadata is included; still not loadable by BO7.")
                    has_ff = value.get("zonetool_route_handoff", {}).get("bo3_fastfile_inventory_attached", False)
                    suffix = " BO3 .ff/.xpak hashes are included; archives were not copied." if has_ff else " No BO3 .ff/.xpak inventory was selected."
                    messagebox.showinfo("Converter", f"Converted {value['rooms']} room models and validated the ZIP.\n\nThe Hina route format is still unpublished; this is not loadable by BO7.{suffix}\nKeep source-art ZIPs private.")
        except queue.Empty:
            pass
        self.root.after(100, self.poll)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("project", type=Path)
        parser.add_argument("--out", type=Path, required=True)
        parser.add_argument("--bo3-usermap", type=Path, help="optional BO3 usermap folder; only a path/size/SHA-256 inventory is added, not the archives")
        args = parser.parse_args()
        try:
            convert(args.project, args.out, bo3_usermap=args.bo3_usermap)
        except (OSError, ValueError, RuntimeError, KeyError) as exc:
            parser.exit(1, f"Conversion failed: {exc}\n")
    else:
        app = tk.Tk()
        App(app)
        app.mainloop()
