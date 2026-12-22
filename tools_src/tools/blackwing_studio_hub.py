"""Blackwing Studio Control, Readiness, Build Queue & Automatic Recovery Hub.

Integrates existing Blackwing pipelines (asset_readiness, linker lock, resource guards,
and rollback checkpoints) without duplicating converters or bypassing owner-gated rules.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

BUILD_STATES = ("queued", "running", "completed", "failed", "blocked")
PERF_PRESETS = ("Original", "Balanced", "Performance", "Custom", "Automatic")
SHARED_LINKER_LOCK_PATH = Path(r"E:\Blackwing_Temp\acts.lock")
# bo7-linker is deliberately NOT approved here: the single linker execution
# path is custom_ff_core.run_linker -> _run_locked (shared acts lock, no
# broad-except re-run). A hub command job must not become a second path.
APPROVED_EXECUTABLES = {
    "py", "py.exe", "python", "python.exe",
    "gltfpack", "gltfpack.exe",
}
# "bo7-linker" in any argument too (Rev31): an approved python + tools/ script
# (e.g. bw_acts_lock.py run -- <cmd>) must not become a linker path either.
FORBIDDEN_ARG_PATTERNS = ("cod25", "blackops7.exe", "bo7.exe", "--install-live", "--launch-bo7", "bo7-linker")
DEFAULT_GLTFPACK = Path(r"F:\Blackwing_Tools\meshoptimizer\v1.3\gltfpack.exe")
EXPECTED_GLTFPACK_SHA256 = "a082a0db2332908133100332caeeddaa304afcf5e8094adc755ebdea8c720984"
TOOLS_ROOT = Path(__file__).resolve().parent


def measure_system_resources(staging_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Measure real host CPU, RAM, and disk availability (fail-closed if unavailable)."""
    disks: Dict[str, float] = {}
    for drv in ("C:", "F:"):
        p = Path(drv + "\\") if os.name == "nt" else Path("/")
        if p.exists():
            try:
                usage = shutil.disk_usage(p)
                disks[drv] = round(usage.free / (1024 ** 3), 2)
            except OSError:
                pass
    if staging_dir is not None and Path(staging_dir).exists():
        try:
            usage = shutil.disk_usage(staging_dir)
            disks["staging_gb_free"] = round(usage.free / (1024 ** 3), 2)
        except OSError:
            pass

    ram_pct: Optional[float] = None
    if os.name == "nt":
        try:
            class _MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]
            st = _MEMORYSTATUSEX()
            st.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
                ram_pct = float(st.dwMemoryLoad)
        except Exception:
            ram_pct = None
    elif Path("/proc/meminfo").is_file():
        try:
            mem = {}
            for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
                parts = line.split()
                if len(parts) >= 2:
                    mem[parts[0].rstrip(":")] = int(parts[1])
            if mem.get("MemTotal") and "MemAvailable" in mem:
                ram_pct = round((1.0 - mem["MemAvailable"] / mem["MemTotal"]) * 100.0, 2)
        except Exception:
            ram_pct = None

    cpu_pct: Optional[float] = None
    if os.name == "nt":
        try:
            class _FILETIME(ctypes.Structure):
                _fields_ = [("dwLowDateTime", ctypes.c_uint32), ("dwHighDateTime", ctypes.c_uint32)]
            def _ft(ft):
                return (ft.dwHighDateTime << 32) | ft.dwLowDateTime
            idle1, kern1, user1 = _FILETIME(), _FILETIME(), _FILETIME()
            idle2, kern2, user2 = _FILETIME(), _FILETIME(), _FILETIME()
            if ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle1), ctypes.byref(kern1), ctypes.byref(user1)):
                time.sleep(0.05)
                if ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle2), ctypes.byref(kern2), ctypes.byref(user2)):
                    d_idle = _ft(idle2) - _ft(idle1)
                    d_tot = (_ft(kern2) - _ft(kern1)) + (_ft(user2) - _ft(user1))
                    if d_tot > 0:
                        cpu_pct = round(max(0.0, min(100.0, (1.0 - d_idle / d_tot) * 100.0)), 2)
        except Exception:
            cpu_pct = None
    else:
        try:
            load1, _, _ = os.getloadavg()
            cores = os.cpu_count() or 1
            cpu_pct = round(min(100.0, (load1 / cores) * 100.0), 2)
        except Exception:
            cpu_pct = None

    if not disks or ram_pct is None or cpu_pct is None:
        return {
            "measured": False,
            "error": f"Required host resource measurements unavailable (disks={bool(disks)}, ram={ram_pct is not None}, cpu={cpu_pct is not None})",
            "disks_gb_free": disks,
            "ram_pct": ram_pct,
            "cpu_pct": cpu_pct,
        }
    return {
        "measured": True,
        "disks_gb_free": disks,
        "ram_pct": ram_pct,
        "cpu_pct": cpu_pct,
    }


def _import_local(name: str):
    """Import a module that lives beside the hub (works whether the hub was
    imported top-level or as tools.blackwing_studio_hub)."""
    import importlib
    if str(TOOLS_ROOT) not in sys.path:
        sys.path.insert(0, str(TOOLS_ROOT))
    return importlib.import_module(name)


def _load_json_arg(value: Any, label: str) -> Dict[str, Any]:
    """A dict, or a path to a JSON file. Anything else fails closed."""
    if isinstance(value, dict):
        return value
    if isinstance(value, (str, Path)) and Path(value).is_file():
        doc = json.loads(Path(value).read_text(encoding="utf-8"))
        if isinstance(doc, dict):
            return doc
    raise ValueError(f"{label} must be a JSON object or a path to one: {value!r}")


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _atomic_json(path: Path, data: Any) -> None:
    """Write JSON via a same-directory temp file + os.replace (no torn state)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp{os.getpid()}")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _read_glb_doc(glb_path: Path):
    p = Path(glb_path); raw = p.read_bytes()
    if len(raw) < 20 or raw[:4] != b"glTF":
        raise ValueError(f"Not a valid GLB file: {p}")
    chunk_len, chunk_type = struct.unpack_from("<II", raw, 12)
    if chunk_type != 0x4E4F534A or 20 + chunk_len > len(raw):
        raise ValueError("Missing/truncated GLB JSON chunk")
    return raw, json.loads(raw[20:20 + chunk_len].decode("utf-8"))


def _accessor(accessors, idx):
    return accessors[idx] if isinstance(idx, int) and 0 <= idx < len(accessors) else None


def _pid_alive(pid: int) -> bool:
    """Return True if a process with the given PID is currently active (Windows STILL_ACTIVE=259 check)."""
    if not isinstance(pid, int) or pid <= 0:
        return False
    if os.name == "nt":
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        h = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not h:
            return False
        try:
            code = ctypes.c_ulong(0)
            ok = ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
            return bool(ok and code.value == STILL_ACTIVE)
        finally:
            ctypes.windll.kernel32.CloseHandle(h)
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:  # POSIX zombie (unreaped own child) is dead, like Windows !STILL_ACTIVE
        return Path(f"/proc/{pid}/stat").read_text().rsplit(") ", 1)[1].split()[0] != "Z"
    except Exception:
        return True


def _terminate_tree(pid: int) -> bool:
    """Terminate an owned child tree and CONFIRM the root is dead. POSIX kills
    the process group only when pid leads it (run_command_job uses a new
    session); otherwise only pid. Windows: taskkill /T, rc checked."""
    if not _pid_alive(pid):
        return True
    try:
        if os.name == "nt":
            r = subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, timeout=10)
            if r.returncode != 0:
                return not _pid_alive(pid)
        else:
            import signal
            def _descendants(root):
                kids={}
                for e in Path("/proc").iterdir():
                    if e.name.isdigit():
                        try: kids.setdefault(int((e/"stat").read_text().rsplit(") ",1)[1].split()[1]),[]).append(int(e.name))
                        except Exception: pass
                out=[]; stack=list(kids.get(root,[]))
                while stack:
                    c=stack.pop(); out.append(c); stack+=kids.get(c,[])
                return out
            _tree=[pid]+_descendants(pid)
            for sig in (signal.SIGTERM, signal.SIGKILL):
                try:
                    if os.getpgid(pid) == pid: os.killpg(pid, sig)
                    else:
                        for _p in reversed(_tree):
                            try: os.kill(_p, sig)
                            except OSError: pass
                except OSError: break
                for _ in range(40):
                    if not _pid_alive(pid): return True
                    time.sleep(0.05)
    except Exception:
        return not _pid_alive(pid)
    for _ in range(40):
        if not _pid_alive(pid): return True
        time.sleep(0.05)
    return not _pid_alive(pid)


def inspect_glb_metrics(glb_path: Path) -> Dict[str, Any]:
    """Exact GLB JSON counts. Primitives are NOT draw calls; LODs are not
    inferred from a preset name -- both stay None (unknown) here."""
    raw, doc = _read_glb_doc(glb_path)
    accessors = doc.get("accessors", [])
    triangles = vertices = surfaces = non_triangle = 0
    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            surfaces += 1
            pos = _accessor(accessors, prim.get("attributes", {}).get("POSITION"))
            if pos is not None:
                vertices += int(pos.get("count", 0))
            if prim.get("mode", 4) != 4:
                non_triangle += 1; continue
            ind = _accessor(accessors, prim.get("indices"))
            src = ind if ind is not None else pos
            if src is not None:
                triangles += int(src.get("count", 0)) // 3
    return {"bytes": len(raw), "triangles": triangles, "vertex_count": vertices,
            "surface_count": surfaces, "primitive_count": surfaces,
            "non_triangle_primitives": non_triangle,
            "material_count": len(doc.get("materials", [])),
            "draw_calls": None, "lod_available": None}

def verify_glb_equivalence(src_glb: Path, opt_glb: Path, max_bound_drift: float = 0.01) -> Dict[str, Any]:
    """Fail-closed offline structure check: attributes, EXACT material
    count/names, texture/image counts and AABB. Never visual equivalence:
    UV/normal values, material assignment and appearance are not compared."""
    def info(p):
        _, doc = _read_glb_doc(p); accessors = doc.get("accessors", [])
        attrs, mins, maxs, bounded = set(), [float("inf")]*3, [float("-inf")]*3, 0
        prims = 0
        for mesh in doc.get("meshes", []):
            for prim in mesh.get("primitives", []):
                prims += 1; attrs.update(prim.get("attributes", {}).keys())
                acc = _accessor(accessors, prim.get("attributes", {}).get("POSITION"))
                if acc and len(acc.get("min") or []) == 3 and len(acc.get("max") or []) == 3:
                    bounded += 1
                    for i in range(3):
                        mins[i] = min(mins[i], float(acc["min"][i])); maxs[i] = max(maxs[i], float(acc["max"][i]))
        mats = doc.get("materials", [])
        samplers, textures = doc.get("samplers", []), doc.get("textures", [])
        mat_sigs = []
        for m in mats:  # Rev19 defaults/rounding + sampler restored, index/type guarded
            pbr = m.get("pbrMetallicRoughness") if isinstance(m.get("pbrMetallicRoughness"), dict) else {}
            bct = pbr.get("baseColorTexture") if isinstance(pbr.get("baseColorTexture"), dict) else {}
            tex_idx = bct.get("index"); samp = None
            if isinstance(tex_idx, int) and not isinstance(tex_idx, bool) and 0 <= tex_idx < len(textures):
                si = textures[tex_idx].get("sampler")
                if isinstance(si, int) and not isinstance(si, bool) and 0 <= si < len(samplers):
                    s_obj = samplers[si]
                    # glTF 2.0 spec §5.26: wrapS and wrapT default to 10497 (REPEAT) when omitted.
                    samp = (s_obj.get("magFilter"), s_obj.get("minFilter"), s_obj.get("wrapS", 10497), s_obj.get("wrapT", 10497))
            def _num(x, default):
                try:
                    return round(float(x), 4) if not isinstance(x, bool) else ("invalid", repr(x))
                except (TypeError, ValueError):
                    return ("invalid", repr(x)) if x is not None else default
            def _vec(x, default):
                if not isinstance(x, (list, tuple)):
                    return tuple(default) if x is None else ("invalid", repr(x))
                return tuple(_num(v, None) for v in x)
            amode = str(m.get("alphaMode", "OPAQUE"))
            mat_sigs.append((str(m.get("name", "")), amode,
                _num(m.get("alphaCutoff"), 0.5) if amode == "MASK" else None,
                _vec(pbr.get("baseColorFactor"), [1.0, 1.0, 1.0, 1.0]),
                _num(pbr.get("metallicFactor"), 1.0), _num(pbr.get("roughnessFactor"), 1.0),
                _vec(m.get("emissiveFactor"), [0.0, 0.0, 0.0]), tex_idx is not None,
                samp,  # Rev19 computed but DROPPED the sampler; restored here
                bool(m.get("normalTexture")), bool(m.get("emissiveTexture")),
                m.get("doubleSided") is True))
        return {"attrs": sorted(attrs), "min": mins, "max": maxs, "bounded": bounded,
                "primitives": prims, "materials": len(mats),
                "material_names": sorted(str(m.get("name", "")) for m in mats),
                "mat_sigs": sorted(mat_sigs, key=repr),  # repr: None/float mixes must not crash
                "textures": len(textures), "images": len(doc.get("images", []))}
    s_, o = info(src_glb), info(opt_glb)
    bounds_ok = bool(s_["primitives"]) and s_["bounded"] == s_["primitives"] and o["bounded"] == o["primitives"] and o["primitives"] > 0
    dmin = [round(abs(a-b), 6) for a, b in zip(s_["min"], o["min"])] if bounds_ok else []
    dmax = [round(abs(a-b), 6) for a, b in zip(s_["max"], o["max"])] if bounds_ok else []
    max_drift = max(dmin + dmax) if dmin else None
    attrs_ok = set(s_["attrs"]).issubset(set(o["attrs"]))
    mats_ok = (o["materials"] == s_["materials"] and o["material_names"] == s_["material_names"]
               and o["mat_sigs"] == s_["mat_sigs"] and o["textures"] == s_["textures"] and o["images"] == s_["images"])
    passed = bool(attrs_ok and mats_ok and bounds_ok and max_drift is not None and max_drift <= max_bound_drift)
    return {"passed": passed, "attrs_ok": attrs_ok, "mats_ok": mats_ok, "bounds_ok": bounds_ok,
            "max_drift": max_drift, "dmin": dmin, "dmax": dmax,
            "source": s_, "optimized": o, "visual_equivalence": False,
            "note": "Structure/AABB only; UV, normal, assignment and appearance uncompared."}

def optimize_glb_with_preset(
    src_glb: Path,
    out_glb: Path,
    preset: str = "Balanced",
    gltfpack_path: Path = DEFAULT_GLTFPACK,
    perf_center: Optional["PerformanceCenter"] = None,
    map_id: Optional[str] = None,
    build_version: str = "wave6",
    custom_ratio: Optional[float] = None,
    asset_type: str = "map",
    overwrite: bool = False,
    lossless_mesh: Any = None,
    on_child: Any = None,
) -> Dict[str, Any]:
    """Run validated gltfpack optimization on a visual GLB (preserving source & collision)."""
    if preset not in PERF_PRESETS:
        raise ValueError(f"Unsupported preset: {preset}")
    effective_preset = preset
    if preset == "Automatic":
        effective_preset = recommend_optimization_preset(asset_type=asset_type)["preset"]
    if preset == "Custom" and (custom_ratio is None or isinstance(custom_ratio, bool) or not (0.25 <= float(custom_ratio) <= 1.0)):
        raise ValueError("Custom preset requires custom_ratio in [0.25, 1.0]")
    if not Path(gltfpack_path).is_file():
        raise FileNotFoundError(f"gltfpack not found: {gltfpack_path}")
    src = Path(src_glb)
    out = Path(out_glb)
    if src.resolve() == out.resolve():
        raise ValueError("Output path must differ from source to preserve original asset.")
    if out.exists() and not overwrite:
        raise FileExistsError(f"Refusing to overwrite existing output: {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    # Lossless exact-geometry lane, called FROM optimization when the caller
    # supplies the documented bw_lossless_mesh_v1 sidecar (dict or JSON path).
    # No GLB->sidecar producer exists in sync, so absence is reported as
    # unknown, never as lossless-verified; a supplied mesh that fails its
    # own equivalence raises before gltfpack runs.
    lossless = {"called": False, "status": "unknown",
                "reason": "no bw_lossless_mesh_v1 sidecar supplied; GLB producer absent from sync"}
    lossless_payload = None
    if lossless_mesh is not None:
        _lg = _import_local("bw_lossless_geometry")
        _mesh = _load_json_arg(lossless_mesh, "lossless_mesh")
        _opt_mesh, _lrep = _lg.optimize(_mesh)
        lossless = {"called": True, "status": "passed" if _lrep["equivalence"]["passed"] else "failed",
                    "report": _lrep}
        lossless_payload = {"before": _mesh, "after": _opt_mesh}
        if lossless["status"] != "passed":
            raise RuntimeError(f"lossless geometry equivalence failed: {_lrep['equivalence']}")
    before = inspect_glb_metrics(src)
    cmd = [str(gltfpack_path), "-i", str(src), "-o", str(out), "-noq"]
    if effective_preset == "Balanced":
        cmd.extend(["-si", "0.7", "-slb"])
    elif effective_preset == "Performance":
        cmd.extend(["-si", "0.45", "-slb"])
    elif effective_preset == "Custom":
        cmd.extend(["-si", str(float(custom_ratio)), "-slb"])
    _kw = {"start_new_session": True} if os.name != "nt" else {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, **_kw)
    if on_child is not None:
        on_child(proc.pid)  # job records child_pid: cancel_job can tree-kill it
    try:
        _out, _err = proc.communicate(timeout=180)
    except subprocess.TimeoutExpired:
        _terminate_tree(proc.pid)
        raise RuntimeError("gltfpack timeout after 180s (tree terminated)")
    if proc.returncode != 0:
        raise RuntimeError(f"gltfpack failed ({proc.returncode}): {(_err or _out)[:300]}")
    after = inspect_glb_metrics(out)
    equivalence = verify_glb_equivalence(src, out)
    if perf_center is not None and map_id and equivalence["passed"]:
        perf_center.record(
            map_id=map_id,
            build_version=build_version,
            preset=effective_preset,
            triangles=after["triangles"],
            vertex_count=after["vertex_count"],
            surface_count=after["surface_count"],
            material_count=after["material_count"],
            draw_calls=None,  # primitives != engine draw calls
            lod_available=None,  # simplification does not generate an LOD chain; source LODs uninspected
            measurement_type="offline_estimate",
            source=f"gltfpack:{gltfpack_path.name}",
        )
    return {"preset": effective_preset, "requested_preset": preset, "before": before, "after": after, "output": str(out),
            "equivalence": equivalence, "offline_gate_passed": equivalence["passed"],
            "lossless_geometry": lossless, "lossless_payload": lossless_payload,
            "performance_recorded": bool(perf_center is not None and map_id and equivalence["passed"]),
            "note": "No -km/-kn added: not documented in staged meshopt RESEARCH_REPORT.md; owning lane to confirm flags. Offline structure only; no FPS/visual claim."}
READINESS_STAGES = (
    "conversion",
    "validation",
    "packaging",
    "installation",
    "gameplay_verification",
)

FAILURE_SIGNATURES: List[Tuple[str, str, str, bool]] = [
    ("missing_texture", "not exported|missing image|missing texture", "Run texture gap audit and export missing source PNGs to staging.", True),
    ("unsupported_material", "invalid material|unsupported shader|alpha_blend|unsupported material", "Preserve source material metadata, apply verified hybrid fallback, and log compatibility warning.", True),
    ("skeleton_mismatch", "bone mismatch|skeleton mismatch|rig mismatch", "Keep character/weapon in hybrid linker lane and log bone mapping gap.", False),
    ("garment_deformation", "garment|cloth deform|skinning weight|weight overflow", "Switch asset to lossless Original preset (disable static simplification on skinned meshes).", True),
    ("broken_animation", "animation failed|broken anim|xanim|anim curve", "Validate source rig compatibility and isolate single animation clip in offline preview.", False),
    ("linker_failure", "linker lock|bw_acts_lock|already locked|linker failed|bo7-linker", "Check shared linker lock and inspect linker error log; never run concurrent linker builds.", False),
    ("missing_dependency", "missing xmodel|xmodel_export not found|missing dependency|file not found", "Run automatic dependency resolver against BO3 model_export and source-game registry.", True),
    ("collision_failure", "collision|clipmap|falling through|navmesh", "Restore untouched original reconstructed collision mesh and verify floor/door clearances.", True),
    ("memory_exhaustion", "no space left|disk full|insufficient disk|out of memory|vram|zone memory", "Move scratch/staging to F:, enforce resource gate, and switch map visual mesh to Balanced preset.", True),
    ("native_loading_failure", "req-01|req-02|req-03|req-04|req-05|native load|fastfile crash", "Isolate failing asset in Project 1000 minimal test; keep hybrid/standalone fallback active.", False),
]


def recommend_optimization_preset(snapshot: Optional[Dict[str, Any]] = None, asset_type: str = "map") -> Dict[str, Any]:
    """Hardware-aware preset recommendation without promising unverified FPS targets."""
    if asset_type in ("character", "weapon"):
        return {
            "preset": "Original",
            "reason": f"Asset type '{asset_type}' uses skinned/animated rigs; static mesh simplification is disabled to preserve deformation.",
            "note": "Offline recommendation only; live FPS requires gameplay measurement.",
        }
    snap = snapshot if snapshot is not None else get_resource_snapshot()
    vram_total = snap.get("vram_total_mb")
    if vram_total is not None and vram_total < 6144:
        preset = "Performance"
        reason = f"Detected {int(vram_total)} MB VRAM (<6 GB); Performance preset reduces visual triangle/VRAM footprint."
    elif vram_total is not None and vram_total >= 16384:
        preset = "Original"
        reason = f"Detected {int(vram_total)} MB VRAM (>=16 GB); Original lossless deduplication + overdraw optimization recommended."
    else:
        preset = "Balanced"
        reason = "Balanced preset recommended (30% triangle reduction with border locking and UV/normal preservation)."
    return {"preset": preset, "reason": reason, "note": "Offline recommendation only; live FPS requires gameplay measurement."}


class MaterialCompatibilityCenter:
    """Detects material classes and preserves unsupported source metadata without silently discarding."""

    @staticmethod
    def inspect_material_dict(mat: Dict[str, Any]) -> Dict[str, Any]:
        name = str(mat.get("name", "unnamed"))
        alpha_mode = str(mat.get("alphaMode", "OPAQUE")).upper()
        pbr = mat.get("pbrMetallicRoughness", {}) if isinstance(mat.get("pbrMetallicRoughness"), dict) else {}
        classes: List[str] = []
        warnings: List[str] = []
        if alpha_mode == "MASK":
            classes.append("alpha_cutout")
            warnings.append("Verify alpha-cutout support on hybrid BO7 carrier.")
        elif alpha_mode == "BLEND":
            classes.append("alpha_blend")
            warnings.append("Alpha-blend transparency is unverified on hybrid BO7 path; preserve source metadata.")
        else:
            classes.append("opaque")
        if mat.get("emissiveTexture") or any(float(x) > 0 for x in (mat.get("emissiveFactor") or [0, 0, 0])):
            classes.append("emissive")
        if "decal" in name.lower():
            classes.append("decal")
        if mat.get("normalTexture"):
            classes.append("normal_map")
        if pbr.get("metallicRoughnessTexture"):
            classes.append("specular_roughness")
        if "lightmap" in name.lower() or mat.get("occlusionTexture"):
            classes.append("lightmap")
        if mat.get("extensions") and any("shader" in k.lower() for k in mat["extensions"]):
            classes.append("unsupported_shader")
            warnings.append("Custom shader extension preserved in source metadata; not translated automatically.")
        return {
            "name": name,
            "classes": classes,
            "warnings": warnings,
            "preserved_source": mat,
        }

    @classmethod
    def inspect_glb_materials(cls, glb_path: Path) -> Dict[str, Any]:
        raw = Path(glb_path).read_bytes()
        clen, _ = struct.unpack_from("<II", raw, 12)
        doc = json.loads(raw[20 : 20 + clen].decode("utf-8"))
        mats = [cls.inspect_material_dict(m) for m in doc.get("materials", [])]
        summary: Dict[str, int] = {}
        for m in mats:
            for c in m["classes"]:
                summary[c] = summary.get(c, 0) + 1
        return {"material_count": len(mats), "class_counts": summary, "materials": mats}


class AdvancedValidationGate:
    """Expanded conversion validation gate; never claims offline checks equal complete live visual equivalence."""

    @staticmethod
    def validate(
        src_glb: Path,
        opt_glb: Path,
        asset_type: str = "map",
        has_collision: Optional[bool] = None,
        has_spawns: Optional[bool] = None,
        has_skeleton: Optional[bool] = None,
    ) -> Dict[str, Any]:
        eq = verify_glb_equivalence(src_glb, opt_glb)
        mats = MaterialCompatibilityCenter.inspect_glb_materials(opt_glb)
        issues: List[str] = []
        if not eq["passed"]:
            issues.append(f"Geometry/attribute equivalence failed (max_drift={eq['max_drift']})")
        if asset_type == "map" and has_collision is not True:
            issues.append("Independent collision mesh missing or unverified")
        if asset_type == "map" and has_spawns is not True:
            issues.append("Spawn/navigation validation missing or unverified")
        if asset_type in ("character", "weapon") and has_skeleton is not True:
            issues.append("Missing or unknown skeleton/bone compatibility verification (explicit True required)")
        return {
            "offline_gate_passed": len(issues) == 0,
            "complete_visual_equivalence": False,
            "live_gameplay_verified": False,
            "note": "Offline geometry/attribute checks alone do not certify live visual or gameplay equivalence.",
            "issues": issues,
            "equivalence": eq,
            "materials": mats["class_counts"],
        }


class CapabilityRegistry:
    """Versioned shared developer capability registry."""

    def __init__(self, registry_file: Path):
        self.registry_file = Path(registry_file)
        self.registry_file.parent.mkdir(parents=True, exist_ok=True)
        self.entries: Dict[str, Dict[str, Any]] = {}
        self.load_error: Optional[str] = None
        if self.registry_file.exists():
            try:
                data = json.loads(self.registry_file.read_text(encoding="utf-8"))
                if not isinstance(data, dict):
                    raise ValueError("registry root is not an object")
                self.entries = data
            except Exception as e:  # never silently empty a corrupt registry
                self.load_error = f"{type(e).__name__}: {e}"

    def register(
        self,
        tool_name: str,
        version: str,
        agent: str,
        asset_types: List[str],
        dependencies: List[str],
        validation_status: str,
        limitations: str,
        evidence_path: str,
        integration_status: str = "integrated",
    ) -> Dict[str, Any]:
        if self.load_error:
            raise RuntimeError(f"refusing to overwrite unreadable capability registry: {self.load_error}")
        rec = {
            "tool_name": tool_name,
            "version": version,
            "responsible_agent": agent,
            "supported_asset_types": asset_types,
            "required_dependencies": dependencies,
            "validation_status": validation_status,
            "known_limitations": limitations,
            "evidence_location": evidence_path,
            "integration_status": integration_status,
            "updated_at": time.time(),
        }
        self.entries[tool_name] = rec
        _atomic_json(self.registry_file, self.entries)
        return rec

    def summary(self, claimed_total: Optional[int] = None) -> Dict[str, Any]:
        """Honest counts only. Registry entries are NOT capabilities unless a
        canonical capability list says so; no percentage is computed."""
        from collections import Counter
        out: Dict[str, Any] = {
            "registry_entries": len(self.entries),
            "names": sorted(self.entries),
            "validation_states": dict(Counter(str(v.get("validation_status")) for v in self.entries.values())),
            "integration_states": dict(Counter(str(v.get("integration_status")) for v in self.entries.values())),
            "load_error": self.load_error,
            "canonical_capability_list": False,
        }
        if claimed_total is not None:
            out["claimed_total"] = claimed_total
            out["matches_claimed_total"] = len(self.entries) == claimed_total
        return out


def get_resource_snapshot(drives: Tuple[str, ...] = ("C:", "E:", "F:")) -> Dict[str, Any]:
    """Return local CPU, RAM/commit, disk, GPU/VRAM and BO7 state without paid services."""
    snap: Dict[str, Any] = {
        "timestamp": time.time(),
        "disks_gb_free": {},
        "cpu_pct": None,
        "ram_pct": None,
        "ram_available_mb": None,
        "commit_used_mb": None,
        "commit_limit_mb": None,
        "commit_headroom_mb": None,
        "gpu_util_pct": None,
        "vram_used_mb": None,
        "vram_total_mb": None,
        "vram_free_mb": None,
        "gaming_process_running": False,
    }
    try:
        mode_state = json.loads(Path(r"E:\Blackwing_Temp\assistant\work_mode.json").read_text(encoding="utf-8"))
        snap["work_mode"] = mode_state.get("work_mode", "development")
    except (OSError, ValueError, AttributeError):
        snap["work_mode"] = "development"
    for drv in drives:
        p = Path(drv + "\\")
        if p.exists():
            try:
                usage = shutil.disk_usage(p)
                snap["disks_gb_free"][drv] = round(usage.free / (1024 ** 3), 2)
            except OSError:
                pass
    try:
        import psutil  # type: ignore
        snap["cpu_pct"] = psutil.cpu_percent(interval=0.05)
        vm = psutil.virtual_memory()
        snap["ram_pct"] = vm.percent
        snap["ram_available_mb"] = round(vm.available / (1024 ** 2), 1)
    except Exception:
        pass
    if os.name == "nt":
        try:
            class _MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            ms = _MEMORYSTATUSEX(); ms.dwLength = ctypes.sizeof(ms)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms)):
                snap["commit_limit_mb"] = round(ms.ullTotalPageFile / (1024 ** 2), 1)
                snap["commit_headroom_mb"] = round(ms.ullAvailPageFile / (1024 ** 2), 1)
                snap["commit_used_mb"] = round((ms.ullTotalPageFile - ms.ullAvailPageFile) / (1024 ** 2), 1)
                if snap["ram_available_mb"] is None:
                    snap["ram_available_mb"] = round(ms.ullAvailPhys / (1024 ** 2), 1)
        except Exception:
            pass
    try:
        import psutil  # type: ignore
        snap["gaming_process_running"] = any(
            (p.info.get("name") or "").lower() in ("cod25-cod.exe", "cod.exe", "blackops7.exe")
            for p in psutil.process_iter(["name"]))
    except Exception:
        if os.name == "nt":
            try:
                out = subprocess.check_output(["tasklist", "/FI", "IMAGENAME eq cod25-cod.exe", "/NH"],
                                              stderr=subprocess.DEVNULL, timeout=3, text=True)
                snap["gaming_process_running"] = "cod25-cod.exe" in out.lower()
            except Exception:
                pass
    if snap["gaming_process_running"]:
        snap["work_mode"] = "gaming"
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total,memory.free", "--format=csv,noheader,nounits"],
            stderr=subprocess.DEVNULL,
            timeout=2,
            text=True,
        ).strip()
        if out:
            parts = [x.strip() for x in out.splitlines()[0].split(",")]
            if len(parts) >= 1:
                snap["gpu_util_pct"] = float(parts[0])
            if len(parts) >= 3:
                snap["vram_used_mb"] = float(parts[1])
                snap["vram_total_mb"] = float(parts[2])
            if len(parts) >= 4:
                snap["vram_free_mb"] = float(parts[3])
    except Exception:
        pass
    return snap


def check_resource_gate(
    snapshot: Optional[Dict[str, Any]] = None,
    min_free_gb: float = 5.0,
    max_ram_pct: float = 92.0,
    max_cpu_pct: float = 95.0,
    target_drive: str = "F:",
) -> Tuple[bool, List[str]]:
    """Block starting heavy builds when resources are insufficient."""
    snap = snapshot if snapshot is not None else get_resource_snapshot()
    reasons: List[str] = []
    if snap.get("gaming_process_running") or snap.get("work_mode") == "gaming":
        reasons.append("Gaming Mode is active; heavy development jobs are deferred")
    disks = snap.get("disks_gb_free", {})
    if target_drive not in disks:
        reasons.append(f"Target drive {target_drive} not measured/present; refusing heavy build")
    elif disks[target_drive] < min_free_gb:
        reasons.append(f"Insufficient free space on {target_drive} ({disks[target_drive]} GB < {min_free_gb} GB)")
    if "C:" in disks and disks["C:"] < 2.0:
        reasons.append(f"System drive C: critically low ({disks['C:']} GB < 2.0 GB)")
    if snap.get("ram_pct") is not None and snap["ram_pct"] >= max_ram_pct:
        reasons.append(f"RAM utilization too high ({snap['ram_pct']}% >= {max_ram_pct}%)")
    if snap.get("ram_available_mb") is not None and snap["ram_available_mb"] < 8192:
        reasons.append(f"Available RAM below 8192 MB ({snap['ram_available_mb']} MB)")
    if snap.get("commit_headroom_mb") is not None and snap["commit_headroom_mb"] < 4096:
        reasons.append(f"Commit headroom too low ({snap['commit_headroom_mb']} MB < 4096 MB)")
    if snap.get("cpu_pct") is not None and snap["cpu_pct"] >= max_cpu_pct:
        reasons.append(f"CPU utilization too high ({snap['cpu_pct']}% >= {max_cpu_pct}%)")
    if snap.get("vram_free_mb") is not None and snap["vram_free_mb"] < 2048:
        reasons.append(f"VRAM headroom too low ({snap['vram_free_mb']} MB < 2048 MB)")
    return (len(reasons) == 0), reasons


class CoordinatedLinkerLock:
    """File-based cooperative linker lock to prevent uncontrolled concurrent builds."""

    def __init__(self, lock_path: Path):
        self.lock_path = Path(lock_path)

    def acquire(self, owner: str, job_id: str) -> Tuple[bool, Dict[str, Any]]:
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"owner": owner, "job_id": job_id, "pid": os.getpid(), "acquired_at": time.time()}
        try:
            fd = os.open(str(self.lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(payload, f)
            return True, payload
        except FileExistsError:
            try:
                holder = json.loads(self.lock_path.read_text(encoding="utf-8"))
            except Exception:
                holder = {"owner": "unknown"}
            # Re-entrant guard: nested call from same PID + same job_id does not deadlock.
            if holder.get("pid") == os.getpid() and holder.get("job_id") == job_id:
                return True, holder
            return False, holder

    def release(self, job_id: str) -> bool:
        if not self.lock_path.exists():
            return False
        try:
            holder = json.loads(self.lock_path.read_text(encoding="utf-8"))
            if holder.get("job_id") != job_id:
                return False
        except Exception:
            return False
        self.lock_path.unlink(missing_ok=True)
        return True


class BuildQueueManager:
    """Tracks queued, running, completed, failed, and blocked builds with resource + lock gates."""

    def __init__(self, state_dir: Path, lock_path: Optional[Path] = None):
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.queue_file = self.state_dir / "build_queue.json"
        self.lock = CoordinatedLinkerLock(lock_path if lock_path is not None else (self.state_dir / "linker.lock"))
        self.jobs: Dict[str, Dict[str, Any]] = {}
        self._structured_job_id: Optional[str] = None
        self._load()

    def _load(self) -> None:
        if self.queue_file.exists():
            try:
                self.jobs = json.loads(self.queue_file.read_text(encoding="utf-8"))
            except Exception:
                self.jobs = {}

    def _save(self) -> None:
        _atomic_json(self.queue_file, self.jobs)

    def enqueue(
        self,
        job_id: str,
        asset_type: str,
        target: str,
        owner: str = "antigravity",
        experiment_id: Optional[str] = None,
        workspace_root: Optional[Path] = None,
        source_hash: str = "",
        config_hash: str = "",
    ) -> Dict[str, Any]:
        if job_id in self.jobs:
            raise ValueError(f"Duplicate job_id {job_id!r} (state={self.jobs[job_id].get('state')}); refusing to overwrite job history/output ownership")
        exp_id = experiment_id or job_id
        if job_id in self.jobs:
            raise ValueError(f"job_id already exists, refusing to reuse job/output identity: {job_id}")
        import re as _re
        if not _re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", str(job_id)) or ".." in str(job_id) or not _re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", str(exp_id)) or ".." in str(exp_id):
            raise ValueError("unsafe job_id/experiment_id")
        dirs: Dict[str, str] = {}
        if workspace_root is not None:
            base = Path(workspace_root) / exp_id
            for sub in ("recipe", "cache", "temp", "output"):
                p = base / sub
                p.mkdir(parents=True, exist_ok=True)
                dirs[sub + "_dir"] = str(p.resolve())
        job = {
            "job_id": job_id,
            "experiment_id": exp_id,
            "asset_type": asset_type,
            "target": target,
            "owner": owner,
            "state": "queued",
            "reason": "",
            "dirs": dirs,
            "source_hash": source_hash,
            "config_hash": config_hash,
            "contaminated": False,
            "stage": "queued", "progress_pct": 0.0, "child_pid": None,
            "cancel_requested": False,
            "created_at": time.time(),
            "updated_at": time.time(),
        }
        self.jobs[job_id] = job
        self._save()
        return job

    def check_directory_conflict(self, job_id: str) -> Optional[str]:
        """Prevent two active builds from sharing recipe, cache, temp, or output directories."""
        job = self.jobs[job_id]
        my_dirs = {str(Path(v).resolve()).lower() for v in (job.get("dirs") or {}).values() if v}
        if not my_dirs:
            return None
        for other_id, other in self.jobs.items():
            if other_id == job_id or other.get("state") != "running":
                continue
            other_dirs = {str(Path(v).resolve()).lower() for v in (other.get("dirs") or {}).values() if v}
            for a in sorted(my_dirs):
                for b in sorted(other_dirs):
                    if a == b or a.startswith(b + os.sep.lower()) or b.startswith(a + os.sep.lower()) or a.startswith(b + "/") or b.startswith(a + "/"):
                        return f"Shared-directory conflict with active job '{other_id}': {a} overlaps {b}"
        return None

    def try_start(self, job_id: str, resource_snapshot: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        job = self.jobs[job_id]
        if job.get("state") not in ("queued", "blocked"):
            return job  # running/terminal jobs are never silently restarted
        conflict = self.check_directory_conflict(job_id)
        if conflict:
            job["state"] = "blocked"
            job["contaminated"] = True
            job["reason"] = conflict
            job["updated_at"] = time.time()
            self._save()
            return job
        ok_res, reasons = check_resource_gate(resource_snapshot)
        if not ok_res:
            job["state"] = "blocked"
            job["reason"] = "; ".join(reasons)
            job["updated_at"] = time.time()
            self._save()
            return job
        ok_lock, holder = self.lock.acquire(job["owner"], job_id)
        if not ok_lock:
            job["state"] = "blocked"
            job["reason"] = f"Linker lock held by {holder.get('owner')} ({holder.get('job_id')})"
            job["updated_at"] = time.time()
            self._save()
            return job
        job["state"] = "running"
        job["started_at"] = time.time()
        job["last_heartbeat"] = job["started_at"]
        job["reason"] = ""
        job["updated_at"] = time.time()
        self._save()
        return job

    def finish(self, job_id: str, success: bool, reason: str = "") -> Dict[str, Any]:
        job = self.jobs[job_id]
        if job.get("state") in ("completed", "failed"):
            return job
        if self._structured_job_id == job_id:
            self._structured_job_id = None
        now = time.time()
        job["state"] = "completed" if success else "failed"
        job["reason"] = reason
        job["updated_at"] = now
        started_at = job.get("started_at") or job.get("created_at") or now
        job["duration_sec"] = round(max(0.0, now - started_at), 2)
        # Exit 0 proves neither a baseline nor gameplay; vault promotion decides.
        job["known_good_preserved"] = None
        job["stage"] = job["state"]
        if success:
            job["progress_pct"] = 100.0
        self.lock.release(job_id)
        self._save()
        return job

    def update_stage(
        self,
        job_id: str,
        stage: str,
        progress_pct: float,
        worker_cpu_pct: Optional[float] = None,
        worker_ram_mb: Optional[float] = None,
        light_bake_pct: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Record live build-stage progress, light-baking progress, and worker resource heartbeat."""
        job = self.jobs[job_id]
        now = time.time()
        job["stage"] = stage
        job["progress_pct"] = max(0.0, min(100.0, float(progress_pct)))
        job["worker_cpu_pct"] = worker_cpu_pct
        job["worker_ram_mb"] = worker_ram_mb
        if light_bake_pct is not None:
            job["light_bake_pct"] = max(0.0, min(100.0, float(light_bake_pct)))
        job["last_heartbeat"] = now
        job["updated_at"] = now
        self._save()
        return job

    def record_geometry_budget(self, job_id: str, selected_triangles: int, emitted_triangles: int) -> Dict[str, Any]:
        """Track selected vs emitted geometry separately and flag budget overruns."""
        job = self.jobs[job_id]
        job["selected_triangles"] = int(selected_triangles)
        job["emitted_triangles"] = int(emitted_triangles)
        job["budget_overrun"] = int(emitted_triangles) > int(selected_triangles)
        job["updated_at"] = time.time()
        self._save()
        return job

    def cancel_job(self, job_id: str, child_pid: Optional[int] = None) -> Dict[str, Any]:
        """Cancel only after the owned tree is confirmed dead; on failure the
        job stays running and the lock is NOT released (no false safety)."""
        job = self.jobs[job_id]
        job["cancel_requested"] = True
        pid = child_pid or job.get("child_pid")
        killed_tree = False
        job["tree_death_confirmed"] = None  # None = no live child was recorded
        if isinstance(pid, int) and pid > 0 and _pid_alive(pid):
            if not _terminate_tree(pid):
                job["tree_death_confirmed"] = False
                job["reason"] = "Cancel failed: process tree still alive; lock retained"
                job["updated_at"] = time.time(); self._save(); return job
            killed_tree = True
            job["tree_death_confirmed"] = True  # _terminate_tree confirmed the root dead
        job["state"] = "failed"
        job["reason"] = "Cancelled by user/coordinator" + (" (process tree terminated)" if killed_tree else "")
        job["updated_at"] = time.time()
        self.lock.release(job_id)
        self._save()
        return job

    def detect_stalled_jobs(self, stall_seconds: float = 120.0, active_cpu_threshold: float = 5.0) -> Dict[str, List[str]]:
        """Distinguish actively computing jobs from genuinely stalled builds."""
        now = time.time()
        active: List[str] = []
        stalled: List[str] = []
        for jid, job in self.jobs.items():
            if job.get("state") != "running":
                continue
            hb = job.get("last_heartbeat"); hb = job.get("updated_at", 0) if hb is None else hb
            cpu = job.get("worker_cpu_pct")
            # worker_cpu_pct was sampled AT the heartbeat; a stale sample
            # must not keep a silent job "active" forever.
            if (now - hb) <= stall_seconds:
                active.append(jid)
            else:
                stalled.append(jid)
        return {"active_computation": active, "stalled": stalled}

    def recover_interrupted_jobs(self) -> List[str]:
        """Re-queue ONLY the lock holder's job, ONLY when the lock parses and
        its PID is dead. Corrupt/missing lock or non-holder running jobs are
        left alone for adjudication (Giant write-race lesson)."""
        if not self.lock.lock_path.exists():
            return []
        try:
            holder = json.loads(self.lock.lock_path.read_text(encoding="utf-8"))
        except Exception:
            return []
        jid = holder.get("job_id")
        job = self.jobs.get(jid)
        if not job or job.get("state") != "running" or _pid_alive(holder.get("pid", -1)):
            return []
        job["state"] = "queued"; job["reason"] = "Recovered after interruption (lock PID dead)"
        job["updated_at"] = time.time(); self.lock.release(jid); self._save()
        return [jid]

    APPROVED_STRUCTURED_OPERATIONS = {
        "gltfpack_optimize": {
            "requires_owner_authorization": False,
            "required_params": ("input_glb", "output_glb", "preset"),
            "allowed_presets": ("Original", "Balanced", "Performance"),
        },
        "linker_build": {
            "requires_owner_authorization": True,
            "required_params": ("zone", "recipe_path"),
        },
        "acts_compile": {
            "requires_owner_authorization": True,
            "required_params": ("script_path",),
        },
        "live_install": {
            "requires_owner_authorization": True,
            "required_params": ("package_path",),
        },
    }

    def run_structured_operation(
        self,
        job_id: str,
        operation: str,
        params: Dict[str, Any],
        timeout: int = 120,
        resource_snapshot: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Execute only a narrowly scoped, schema-validated queue operation (fail-closed)."""
        spec = self.APPROVED_STRUCTURED_OPERATIONS.get(str(operation or ""))
        if not spec:
            return self.finish(job_id, success=False, reason=f"Rejected unknown structured operation: {operation!r}")
        if spec.get("requires_owner_authorization", True):
            return self.finish(
                job_id,
                success=False,
                reason=f"Blocked owner-gated operation {operation!r}: execution_authorized=False (written owner resolution required)",
            )
        if not isinstance(params, dict):
            return self.finish(job_id, success=False, reason="Structured operation params must be a dict")
        missing = [k for k in spec["required_params"] if not params.get(k)]
        if missing:
            return self.finish(job_id, success=False, reason=f"Missing required params for {operation}: {missing}")
        if set(params) != set(spec["required_params"]):
            return self.finish(job_id, success=False, reason=f"Structured operation {operation} accepts exactly {list(spec['required_params'])}")
        if not all(isinstance(v, str) and v for v in params.values()):
            return self.finish(job_id, success=False, reason="Structured operation params must be non-empty strings")
        if not isinstance(timeout, int) or isinstance(timeout, bool) or not 1 <= timeout <= 3600:
            return self.finish(job_id, success=False, reason="Structured operation timeout must be an int in 1..3600")
        self._structured_job_id = job_id
        if operation == "gltfpack_optimize":
            preset = str(params["preset"])
            if preset not in spec["allowed_presets"]:
                return self.finish(job_id, success=False, reason=f"Unsupported gltfpack preset: {preset!r}")
            in_p = Path(params["input_glb"])
            out_p = Path(params["output_glb"])
            if in_p.suffix.lower() != ".glb" or out_p.suffix.lower() != ".glb":
                return self.finish(job_id, success=False, reason="Structured optimizer paths must both be .glb")
            if in_p.resolve() == out_p.resolve():
                return self.finish(job_id, success=False, reason="Structured optimizer must not run in place")
            if not in_p.is_file():
                return self.finish(job_id, success=False, reason=f"Missing input GLB: {in_p}")
            if not DEFAULT_GLTFPACK.is_file():
                return self.finish(job_id, success=False, reason=f"Approved gltfpack binary not found: {DEFAULT_GLTFPACK}")
            actual_sha = hashlib.sha256(DEFAULT_GLTFPACK.read_bytes()).hexdigest()
            if actual_sha != EXPECTED_GLTFPACK_SHA256:
                return self.finish(job_id, success=False, reason=f"gltfpack SHA-256 mismatch: {actual_sha}")
            cmd = [str(DEFAULT_GLTFPACK), "-i", str(in_p), "-o", str(out_p), "-noq"]
            if preset == "Balanced":
                cmd += ["-si", "0.7"]
            elif preset == "Performance":
                cmd += ["-si", "0.45"]
            return self.run_command_job(job_id, cmd, timeout=timeout, resource_snapshot=resource_snapshot)
        return self.finish(job_id, success=False, reason=f"Unhandled structured operation: {operation!r}")

    def run_command_job(
        self,
        job_id: str,
        cmd: List[str],
        cwd: Optional[str] = None,
        timeout: int = 120,
        resource_snapshot: Optional[Dict[str, Any]] = None,
        recovery_engine: Optional["ConversionRecoveryEngine"] = None,
    ) -> Dict[str, Any]:
        """Execute an approved converter/linker/optimizer subprocess under the shared lock and resource gate."""
        if not cmd:
            return self.finish(job_id, success=False, reason="Empty command rejected")
        exe_name = Path(cmd[0]).name.lower()
        if exe_name not in APPROVED_EXECUTABLES:
            return self.finish(job_id, success=False, reason=f"Blocked unapproved executable: {exe_name}")
        # Prevent arbitrary Python code execution (-c / -m) and require scripts inside tools/.
        if exe_name in ("py", "py.exe", "python", "python.exe"):
            args = [str(a) for a in cmd[1:]]
            if any(a in ("-c", "-m", "--command") for a in args):
                return self.finish(job_id, success=False, reason="Blocked arbitrary Python execution flag (-c/-m)")
            script_arg = next((a for a in args if not a.startswith("-")), None)
            if not script_arg:
                return self.finish(job_id, success=False, reason="Blocked Python invocation without approved script path")
            try:
                resolved = Path(script_arg).resolve()
                if not resolved.is_relative_to(TOOLS_ROOT):
                    return self.finish(job_id, success=False, reason=f"Blocked script outside tools/: {script_arg}")
            except Exception:
                return self.finish(job_id, success=False, reason=f"Invalid script path: {script_arg}")
        joined = " ".join(str(a).lower() for a in cmd)
        for bad in FORBIDDEN_ARG_PATTERNS:
            if bad in joined:
                return self.finish(job_id, success=False, reason=f"Blocked owner-gated operation pattern: {bad}")
        if self._structured_job_id != job_id:
            return self.finish(job_id, success=False, reason="Direct command jobs are disabled; use a structured operation")
        self._structured_job_id = None
        started = self.try_start(job_id, resource_snapshot=resource_snapshot)
        if started["state"] != "running":
            return started
        self.jobs[job_id]["launch_args"] = [str(a) for a in cmd]
        self._save()
        try:
            kw = {"start_new_session": True} if os.name != "nt" else {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
            proc = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, **kw)
            self.jobs[job_id]["child_pid"] = proc.pid  # cancellable via cancel_job
            self._save()
            try:
                stdout, stderr = proc.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                _terminate_tree(proc.pid); raise
            ok = proc.returncode == 0
            out_tail = ((stdout or "") + "\n" + (stderr or "")).strip()[-600:]
            reason = "" if ok else f"exit {proc.returncode}: {out_tail}"
            res = self.finish(job_id, success=ok, reason=reason)
            res["returncode"] = proc.returncode
            if not ok and recovery_engine is not None:
                res["recovery"] = recovery_engine.classify_failure(out_tail)
            return res
        except subprocess.TimeoutExpired:
            return self.finish(job_id, success=False, reason=f"Timeout after {timeout}s")
        except Exception as e:
            return self.finish(job_id, success=False, reason=str(e)[:200])

    def summary_by_state(self) -> Dict[str, List[str]]:
        out: Dict[str, List[str]] = {s: [] for s in BUILD_STATES}
        for jid, j in self.jobs.items():
            out.setdefault(j["state"], []).append(jid)
        return out


class ReadinessRegistry:
    """Tracks map, character, and weapon readiness across the 5 separate stages + preview paths."""

    def __init__(self, state_file: Path):
        self.state_file = Path(state_file)
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self.items: Dict[str, Dict[str, Any]] = {}
        if self.state_file.exists():
            try:
                self.items = json.loads(self.state_file.read_text(encoding="utf-8"))
            except Exception:
                self.items = {}

    def register(
        self,
        item_id: str,
        kind: str,
        source_game: str,
        preview_path: Optional[str] = None,
        missing_deps: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        rec = {
            "id": item_id,
            "kind": kind,
            "source_game": source_game,
            "preview_path": preview_path,
            "preview_exists": bool(preview_path and Path(preview_path).exists()),
            "missing_dependencies": list(missing_deps or []),
            "stages": {s: "not_started" for s in READINESS_STAGES},
            "updated_at": time.time(),
        }
        self.items[item_id] = rec
        self._save()
        return rec

    def set_stage(self, item_id: str, stage: str, status: str) -> Dict[str, Any]:
        if stage not in READINESS_STAGES:
            raise ValueError(f"Unknown stage: {stage}")
        self.items[item_id]["stages"][stage] = status
        self.items[item_id]["updated_at"] = time.time()
        self._save()
        return self.items[item_id]

    def _save(self) -> None:
        _atomic_json(self.state_file, self.items)


class ConversionRecoveryEngine:
    """Classifies conversion failures, prevents repeated failed experiments, and tracks rollback checkpoints."""

    def __init__(self, state_file: Path):
        self.state_file = Path(state_file)
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self.history: Dict[str, Any] = {"tried_signatures": [], "checkpoints": []}
        if self.state_file.exists():
            try:
                self.history = json.loads(self.state_file.read_text(encoding="utf-8"))
            except Exception:
                pass

    def classify_failure(self, log_text: str) -> Dict[str, Any]:
        low = log_text.lower()
        for sig_id, pattern, recommendation, auto_safe in FAILURE_SIGNATURES:
            if any(tok in low for tok in pattern.split("|")):
                return {
                    "signature": sig_id,
                    "recommendation": recommendation,
                    "auto_repair_authorized": False,  # classifier executes no repair
                    "suggested_repair_may_be_safe": auto_safe,
                    "fingerprint": hashlib.sha256((sig_id + ":" + low[:200]).encode()).hexdigest()[:16],
                }
        return {
            "signature": "unknown_failure",
            "recommendation": "Inspect full conversion log and isolate smallest failing asset.",
            "auto_repair_authorized": False,
            "fingerprint": hashlib.sha256(low[:200].encode()).hexdigest()[:16],
        }

    def record_experiment(self, fingerprint: str, note: str) -> Tuple[bool, str]:
        """Return (allowed, message). Prevents repeating an already-failed experiment fingerprint."""
        if fingerprint in self.history["tried_signatures"]:
            return False, f"Blocked duplicate failed experiment ({fingerprint}); new evidence required."
        self.history["tried_signatures"].append(fingerprint)
        _atomic_json(self.state_file, self.history)
        return True, f"Recorded experiment ({fingerprint}): {note}"

    def record_checkpoint(self, checkpoint_id: str, backup_dir: str, files: List[str]) -> Dict[str, Any]:
        hashes = {}
        for rel in files:
            fp = Path(backup_dir) / rel
            hashes[rel] = hashlib.sha256(fp.read_bytes()).hexdigest() if fp.is_file() else None
        entry = {"checkpoint_id": checkpoint_id, "backup_dir": backup_dir, "files": files,
                 "sha256": hashes, "verified": bool(files) and all(hashes.values()),
                 "created_at": time.time()}
        self.history["checkpoints"].append(entry)
        _atomic_json(self.state_file, self.history)
        return entry

    def execute_safe_repair(
        self,
        signature: str,
        context: Optional[Dict[str, Any]] = None,
        max_retries: int = 2,
    ) -> Dict[str, Any]:
        """Controlled, bounded, reversible offline repair execution. Unknown/destructive repairs stay approval-gated."""
        ctx = context or {}
        max_retries = max(1, min(int(max_retries), 3))
        attempts = self.history.setdefault("repair_attempts", {})
        count = int(attempts.get(signature, 0))
        if count >= max_retries:
            return {"executed": False, "status": "retry_limit_reached", "signature": signature, "attempts": count}
        if signature == "interrupted_build" and isinstance(ctx.get("build_manager"), BuildQueueManager):
            recovered = ctx["build_manager"].recover_interrupted_jobs()
            attempts[signature] = count + 1
            self.state_file.write_text(json.dumps(self.history, indent=2), encoding="utf-8")
            return {"executed": True, "status": "repaired", "signature": signature, "recovered_jobs": recovered}
        if signature in ("failed_optimization", "unsupported_material"):
            # No converter is invoked here: advice only, never "executed".
            # Opaque fallback is a visual-lane/owner decision, NOT genuine alpha or emissive support.
            return {"executed": False, "status": "not_implemented", "signature": signature,
                    "reason": "No repair executor wired; re-run the owning converter with an explicit preset/material decision.",
                    "quality_degradation": "Opaque fallback renders solid; NOT genuine alpha or emissive support."}
        if signature == "stale_lock" and isinstance(ctx.get("build_manager"), BuildQueueManager):
            recovered = ctx["build_manager"].recover_interrupted_jobs()
            attempts[signature] = count + 1
            self.state_file.write_text(json.dumps(self.history, indent=2), encoding="utf-8")
            return {"executed": True, "status": "repaired", "signature": signature, "recovered_jobs": recovered}
        if signature == "corrupted_temp" and ctx.get("temp_dir") and ctx.get("workspace_root"):
            td = Path(ctx["temp_dir"]).resolve(); root = Path(ctx["workspace_root"]).resolve()
            if td.name == "temp" and td.is_relative_to(root) and td.is_dir():
                q = td.parent / f"temp_quarantine_{int(time.time()*1000)}"; q.mkdir()
                for child in td.iterdir():
                    if child.is_file() and not child.is_symlink(): shutil.move(str(child), str(q / child.name))
                attempts[signature] = count + 1
                self.state_file.write_text(json.dumps(self.history, indent=2), encoding="utf-8")
                return {"executed": True, "status": "repaired", "signature": signature, "quarantine_dir": str(q), "reversible": True}
        if signature == "invalid_recipe":
            return {"executed": False, "status": "not_implemented", "signature": signature,
                    "reason": "No recipe file/schema supplied; nothing was reset."}
        return {"executed": False, "status": "approval_required", "signature": signature, "reason": "Unknown or potentially destructive repair requires explicit owner approval."}


class EvidenceDashboard:
    """Unified 6-stage evidence-based completion dashboard (never fabricates percentages or FPS)."""

    STAGES = ("implemented", "offline_verified", "integrated", "pc_verified", "gameplay_verified", "production_ready")

    def __init__(self, state_file: Path):
        self.state_file = Path(state_file)
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self.data: Dict[str, Any] = {"primary_blockers": {}, "capabilities": {}}
        if self.state_file.exists():
            try:
                self.data = json.loads(self.state_file.read_text(encoding="utf-8"))
            except Exception:
                pass

    def set_primary_blocker(self, blocker_id: str, status: str, detail: str) -> None:
        if status not in ("RED", "YELLOW", "GREEN"):
            raise ValueError("status must be RED, YELLOW, or GREEN")
        if status == "GREEN":
            raise ValueError("Board GREEN is Claude 9 sole authority; record evidence on the board, not here")
        self.data["primary_blockers"][blocker_id] = {"status": status, "detail": detail, "updated_at": time.time()}
        self.state_file.write_text(json.dumps(self.data, indent=2), encoding="utf-8")

    def set_capability(self, cap_id: str, stage: str, status: str, evidence: str = "") -> None:
        if stage not in self.STAGES:
            raise ValueError(f"Unknown stage: {stage}")
        if status not in ("RED", "YELLOW", "GREEN"):
            raise ValueError("status must be RED, YELLOW, or GREEN")
        if (status == "GREEN" or stage in ("pc_verified", "gameplay_verified", "production_ready")) and not str(evidence).strip():
            raise ValueError("GREEN/PC/gameplay/production stage requires non-empty evidence")
        self.data["capabilities"][cap_id] = {"stage": stage, "status": status, "evidence": evidence, "updated_at": time.time()}
        self.state_file.write_text(json.dumps(self.data, indent=2), encoding="utf-8")

    def summary(self) -> Dict[str, Any]:
        counts = {"RED": 0, "YELLOW": 0, "GREEN": 0}
        for v in self.data["capabilities"].values():
            counts[v["status"]] = counts.get(v["status"], 0) + 1
        return {"primary_blockers": self.data["primary_blockers"], "capability_counts": counts, "total_tracked": len(self.data["capabilities"])}


class PerformanceCenter:
    """Records map/build telemetry (FPS, frame time, 1%/0.1% lows, geometry, zone memory) and compares presets."""

    def __init__(self, state_file: Path):
        self.state_file = Path(state_file)
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self.records: List[Dict[str, Any]] = []
        if self.state_file.exists():
            try:
                self.records = json.loads(self.state_file.read_text(encoding="utf-8"))
            except Exception:
                self.records = []

    def record(
        self,
        map_id: str,
        build_version: str,
        preset: str = "Original",
        fps: Optional[float] = None,
        frame_time_ms: Optional[float] = None,
        low_1pct_fps: Optional[float] = None,
        triangles: Optional[int] = None,
        vertex_count: Optional[int] = None,
        surface_count: Optional[int] = None,
        material_count: Optional[int] = None,
        draw_calls: Optional[int] = None,
        lod_available: Optional[bool] = None,
        entity_count: Optional[int] = None,
        zone_memory_mb: Optional[float] = None,
        measurement_type: str = "offline_estimate",
        scope: str = "full_map",
        experiment_id: Optional[str] = None,
        source: str = "offline_audit",
        capture_metadata: Optional[Dict[str, Any]] = None,
        low_0_1pct_fps: Optional[float] = None,
    ) -> Dict[str, Any]:
        if preset not in PERF_PRESETS:
            raise ValueError(f"Unsupported preset: {preset}. Expected one of {PERF_PRESETS}")
        if measurement_type not in ("offline_estimate", "measured_gameplay"):
            raise ValueError("measurement_type must be 'offline_estimate' or 'measured_gameplay'")
        if measurement_type == "offline_estimate" and (fps is not None or frame_time_ms is not None or low_1pct_fps is not None or low_0_1pct_fps is not None):
            raise ValueError("Refused: offline_estimate records cannot contain fabricated FPS or frame-time values.")
        if scope not in ("full_map", "regional", "pre_linker", "post_linker"):
            raise ValueError(f"Unsupported scope: {scope}")
        runtime = {"fps": fps, "frame_time_ms": frame_time_ms, "low_1pct_fps": low_1pct_fps,
                   "low_0_1pct_fps": low_0_1pct_fps}
        if measurement_type == "offline_estimate" and any(v is not None for v in runtime.values()):
            raise ValueError("Offline records cannot carry FPS/frame-time/1% lows")
        if measurement_type == "measured_gameplay":
            need = ("tool", "hardware", "resolution", "settings", "route", "duration_sec", "sample_count")
            missing = [k for k in need if not (capture_metadata or {}).get(k)]
            if missing or fps is None:
                raise ValueError(f"measured_gameplay needs fps + capture_metadata {missing}")
        for k, v in {**runtime, "triangles": triangles, "draw_calls": draw_calls}.items():
            if v is not None and (not isinstance(v, (int, float)) or isinstance(v, bool) or v < 0):
                raise ValueError(f"Invalid {k}: {v!r}")
        if fps is not None and low_1pct_fps is not None and low_1pct_fps > fps:
            raise ValueError("1% low cannot exceed average FPS")
        if fps is not None and low_0_1pct_fps is not None and low_0_1pct_fps > fps:
            raise ValueError("0.1% low cannot exceed average FPS")
        rec = {
            "map_id": map_id,
            "build_version": build_version,
            "preset": preset,
            "fps": fps,
            "frame_time_ms": frame_time_ms,
            "low_1pct_fps": low_1pct_fps,
            "low_0_1pct_fps": low_0_1pct_fps,
            "triangles": triangles,
            "vertex_count": vertex_count,
            "surface_count": surface_count,
            "material_count": material_count,
            "draw_calls": draw_calls,
            "lod_available": lod_available,
            "entity_count": entity_count,
            "zone_memory_mb": zone_memory_mb,
            "measurement_type": measurement_type,
            "scope": scope,
            "experiment_id": experiment_id,
            "source": source, "capture_metadata": capture_metadata,
            "recorded_at": time.time(),
        }
        self.records.append(rec)
        _atomic_json(self.state_file, self.records)
        return rec

    def compare_experiments(self, map_id: str, experiment_ids: Tuple[str, ...] = ("A", "B", "C", "D", "E")) -> Dict[str, Any]:
        """Side-by-side comparison of optimization experiments A/B/C/D/E."""
        rows = [r for r in self.records if r.get("map_id") == map_id]
        table: Dict[str, Optional[Dict[str, Any]]] = {}
        for eid in experiment_ids:
            table[eid] = next((r for r in reversed(rows) if r.get("experiment_id") == eid), None)
        return {"map_id": map_id, "experiments": table}

    def check_regression(self, map_id: str, scope: Optional[str] = None) -> Dict[str, Any]:
        """Warn when the newest build performs worse than the previous build in the same scope."""
        rows = [r for r in self.records if r.get("map_id") == map_id and (scope is None or r.get("scope") == scope)]
        if rows:  # never mix offline/measured, scopes or presets
            last = rows[-1]
            rows = [r for r in rows if r.get("scope") == last.get("scope") and r.get("measurement_type") == last.get("measurement_type") and r.get("preset") == last.get("preset")]
        if len(rows) < 2:
            return {"map_id": map_id, "regressed": None, "warnings": [], "note": "Fewer than 2 comparable records"}
        prev, curr = rows[-2], rows[-1]
        warnings: List[str] = []
        if prev.get("fps") is not None and curr.get("fps") is not None and curr["fps"] < prev["fps"]:
            warnings.append(f"FPS regressed: {prev['fps']} -> {curr['fps']}")
        if prev.get("frame_time_ms") is not None and curr.get("frame_time_ms") is not None and curr["frame_time_ms"] > prev["frame_time_ms"]:
            warnings.append(f"Frame time increased: {prev['frame_time_ms']}ms -> {curr['frame_time_ms']}ms")
        if prev.get("draw_calls") is not None and curr.get("draw_calls") is not None and curr["draw_calls"] > prev["draw_calls"]:
            warnings.append(f"Draw calls increased: {prev['draw_calls']} -> {curr['draw_calls']}")
        return {"map_id": map_id, "regressed": len(warnings) > 0, "warnings": warnings}

    def compare(self, map_id: str) -> Dict[str, Any]:
        rows = [r for r in self.records if r.get("map_id") == map_id]
        opt = next((r for r in reversed(rows) if r.get("preset") in ("Balanced", "Performance")), None)
        orig = next((r for r in reversed(rows) if r.get("preset") == "Original" and (opt is None or (r.get("measurement_type") == opt.get("measurement_type") and r.get("scope") == opt.get("scope")))), None)
        delta: Dict[str, Any] = {}
        if orig and opt:
            for k in ("fps", "frame_time_ms", "low_1pct_fps", "low_0_1pct_fps", "triangles", "vertex_count", "surface_count", "draw_calls", "zone_memory_mb"):
                if orig.get(k) is not None and opt.get(k) is not None:
                    delta[k] = round(opt[k] - orig[k], 2)
        return {"map_id": map_id, "original": orig, "optimized": opt, "delta": delta, "history_count": len(rows)}


class DependencyRegistry:
    """Tracks approved vs quarantined external dependencies with full SHA-256 verification."""

    def __init__(self, registry_file: Path):
        self.registry_file = Path(registry_file)
        self.registry_file.parent.mkdir(parents=True, exist_ok=True)
        self.items: Dict[str, Dict[str, Any]] = {}
        if self.registry_file.exists():
            try:
                self.items = json.loads(self.registry_file.read_text(encoding="utf-8"))
            except Exception:
                self.items = {}

    def register_file(self, dep_id: str, file_path: Path, version: str, source_url: str, status: str = "approved") -> Dict[str, Any]:
        if status not in ("approved", "quarantined"):
            raise ValueError("status must be 'approved' or 'quarantined'")
        sha = hashlib.sha256(Path(file_path).read_bytes()).hexdigest()
        rec = {"dep_id": dep_id, "path": str(file_path), "version": version, "source_url": source_url, "sha256": sha, "status": status, "verified_at": time.time()}
        self.items[dep_id] = rec
        _atomic_json(self.registry_file, self.items)
        return rec

    def verify(self, dep_id: str) -> Tuple[bool, str]:
        rec = self.items.get(dep_id)
        if not rec:
            return False, "Dependency not registered"
        if rec["status"] != "approved":
            return False, f"Dependency is {rec['status']}"
        p = Path(rec["path"])
        if not p.exists():
            return False, "Dependency file missing"
        actual = hashlib.sha256(p.read_bytes()).hexdigest()
        if actual != rec["sha256"]:
            rec["status"] = "quarantined"
            _atomic_json(self.registry_file, self.items)
            return False, "SHA-256 mismatch — automatically quarantined"
        return True, "SHA-256 verified"


class BaselineVault:
    """Permanent protection for verified known-good builds with SHA-256 integrity and safe rollback."""

    def __init__(self, vault_dir: Path):
        self.vault_dir = Path(vault_dir)
        self.vault_dir.mkdir(parents=True, exist_ok=True)
        self.index_file = self.vault_dir / "vault_index.json"
        self.index: Dict[str, Any] = {"builds": {}, "known_good_by_map": {}}
        if self.index_file.exists():
            try:
                self.index = json.loads(self.index_file.read_text(encoding="utf-8"))
            except Exception:
                pass

    def _save(self) -> None:
        _atomic_json(self.index_file, self.index)

    def archive_build(
        self,
        build_id: str,
        map_id: str,
        package_path: Path,
        config: Dict[str, Any],
        perf_snapshot: Optional[Dict[str, Any]] = None,
        screenshots: Optional[List[str]] = None,
        verified_gameplay: bool = False,
        contaminated: bool = False,
        failed: bool = False,
    ) -> Dict[str, Any]:
        if not build_id or build_id in (".", "..") or "/" in build_id or "\\" in build_id:
            raise ValueError("Unsafe build_id")
        if build_id in self.index["builds"]:
            raise ValueError(f"Build {build_id!r} already archived; refusing overwrite")
        src = Path(package_path)
        dst_dir = self.vault_dir / build_id
        dst_dir.mkdir(parents=True, exist_ok=True)
        dst = dst_dir / src.name
        shutil.copy2(src, dst)
        sha = hashlib.sha256(dst.read_bytes()).hexdigest()
        rec = {
            "build_id": build_id,
            "map_id": map_id,
            "archived_path": str(dst),
            "sha256": sha,
            "config": config,
            "perf_snapshot": perf_snapshot,
            "screenshots": list(screenshots or []),
            "verified_gameplay": bool(verified_gameplay),
            "contaminated": bool(contaminated),
            "failed": bool(failed),
            "archived_at": time.time(),
        }
        self.index["builds"][build_id] = rec
        self._save()
        return rec

    def promote_known_good(self, build_id: str) -> Tuple[bool, str]:
        """Protect known-good builds: contaminated, failed, or unverified builds cannot overwrite baselines."""
        rec = self.index["builds"].get(build_id)
        if not rec:
            return False, f"Build not found in vault: {build_id}"
        if rec.get("contaminated") or rec.get("failed"):
            return False, f"Refused: contaminated or failed build '{build_id}' cannot be promoted as known-good."
        ok_hash, msg_hash = self.verify_baseline(build_id)
        if not ok_hash:
            return False, f"Refused promotion: {msg_hash}"
        map_id = rec["map_id"]
        cur_id = self.index["known_good_by_map"].get(map_id)
        if cur_id:
            cur = self.index["builds"].get(cur_id, {})
            if cur.get("verified_gameplay") and not rec.get("verified_gameplay"):
                return False, f"Refused: unverified build '{build_id}' cannot replace gameplay-verified baseline '{cur_id}'."
        self.index["known_good_by_map"][map_id] = build_id
        self._save()
        return True, f"Promoted '{build_id}' as known-good baseline for {map_id}."

    def verify_baseline(self, build_id: str) -> Tuple[bool, str]:
        rec = self.index["builds"].get(build_id)
        if not rec:
            return False, "Build not found"
        p = Path(rec["archived_path"])
        if not p.exists():
            return False, "Archived file missing"
        actual = hashlib.sha256(p.read_bytes()).hexdigest()
        return (actual == rec["sha256"]), ("SHA-256 verified" if actual == rec["sha256"] else "SHA-256 mismatch")

    def rollback_to(self, build_id: str, restore_dir: Path) -> Tuple[bool, str]:
        ok, msg = self.verify_baseline(build_id)
        if not ok:
            return False, f"Rollback aborted: {msg}"
        rec = self.index["builds"][build_id]
        src = Path(rec["archived_path"])
        out_dir = Path(restore_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        dst = out_dir / src.name
        if dst.exists():
            return False, f"Rollback refused: {dst} exists (restore to an empty staging dir)"
        shutil.copy2(src, dst)
        return True, str(dst)


class DeveloperSyncManager:
    """Incremental, SHA-256-verified source & evidence sync to existing Blackwing Drive infrastructure.

    - Excludes credentials, tokens, private configs, Nexus internals, and game binaries.
    - Writes read-only snapshot files + manifest.json (with freshness timestamp and SHA-256 hashes).
    - Maintains a separate incoming_patches/ directory with PC-side validation before any merge.
    - Tracks genuine agent acknowledgments (never assumes receipt without an agent-written ack).
    """

    EXCLUDED_PATTERNS = (
        ".token", "token", "secret", "credential", "oauth", ".key", ".pem",
        "blackwing_ai_bridge", "bw_nexus_", "blackwing_drive_relay",
        ".ff", ".gscc", ".exe", ".dll", ".pak", ".xpak",
    )

    def __init__(self, drive_sync_root: Path):
        self.root = Path(drive_sync_root)
        self.snapshot_dir = self.root / "readonly_snapshot"
        self.patches_dir = self.root / "incoming_patches"
        self.acks_dir = self.root / "acks"
        self.manifest_file = self.root / "sync_manifest.json"
        for d in (self.snapshot_dir, self.patches_dir, self.acks_dir):
            d.mkdir(parents=True, exist_ok=True)
        self.manifest: Dict[str, Any] = {"revision": 0, "updated_at": None, "files": {}, "local_drive_write_only": True}
        if self.manifest_file.exists():
            try:
                self.manifest = json.loads(self.manifest_file.read_text(encoding="utf-8"))
            except Exception:
                pass

    @classmethod
    def is_safe_to_sync(cls, rel_path: str) -> Tuple[bool, str]:
        norm = rel_path.replace("\\", "/")
        if not norm or norm.startswith("/") or ":" in norm or ".." in norm.split("/"):
            return False, "Unsafe relative path"
        low = norm.lower()
        for pat in cls.EXCLUDED_PATTERNS:
            if pat in low:
                return False, f"Excluded by safety filter ({pat})"
        return True, "ok"

    def sync_files(self, repo_root: Path, rel_paths: List[str], prune: bool = False) -> Dict[str, Any]:
        repo = Path(repo_root)
        copied: List[str] = []
        unchanged: List[str] = []
        removed: List[str] = []
        skipped: Dict[str, str] = {}
        # Clean up any leftover interrupted staging dirs before starting
        sync_lock_path = self.manifest_file.parent / ".sync.lock"
        if sync_lock_path.exists():
            # Reject concurrent sync if lock is actively held by a live PID
            try:
                lock_info = json.loads(sync_lock_path.read_text(encoding="utf-8"))
                holder_pid = int(lock_info.get("pid", 0))
                if holder_pid and holder_pid != os.getpid() and _pid_alive(holder_pid):
                    raise RuntimeError(f"Concurrent sync blocked: lock held by PID {holder_pid}")
            except (ValueError, OSError):
                pass
        sync_lock_path.write_text(json.dumps({"pid": os.getpid(), "started_at": time.time()}), encoding="utf-8")
        for stale in self.manifest_file.parent.glob(".staging_rev_*"):
            if stale.is_dir():
                shutil.rmtree(stale, ignore_errors=True)

        next_rev = int(self.manifest.get("revision", 0)) + 1
        stage_dir = self.manifest_file.parent / f".staging_rev_{next_rev}"
        staged_records: List[Tuple[str, Path, str, int]] = []

        try:
            for rel in rel_paths:
                ok_safe, reason = self.is_safe_to_sync(rel)
                if not ok_safe:
                    skipped[rel] = reason
                    continue
                src = repo / rel
                if not src.exists() or not src.is_file():
                    skipped[rel] = "missing"
                    continue
                data = src.read_bytes()
                sha = hashlib.sha256(data).hexdigest()
                prev = self.manifest["files"].get(rel, {})
                dst = self.snapshot_dir / rel
                # Verify existing destination bytes to detect silent corruption
                if prev.get("sha256") == sha and dst.exists():
                    if hashlib.sha256(dst.read_bytes()).hexdigest() == sha:
                        unchanged.append(rel)
                        continue
                st_dst = stage_dir / rel
                st_dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, st_dst)
                # Verify staged copy SHA-256 before committing
                if hashlib.sha256(st_dst.read_bytes()).hexdigest() != sha:
                    raise IOError(f"Staged hash mismatch for {rel}")
                staged_records.append((rel, st_dst, sha, len(data)))

            # Commit staged files atomically into snapshot_dir
            for rel, st_dst, sha, size in staged_records:
                dst = self.snapshot_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                os.replace(st_dst, dst)
                if hashlib.sha256(dst.read_bytes()).hexdigest() != sha:
                    raise IOError(f"Destination hash verification failed for {rel}")
                self.manifest["files"][rel] = {"sha256": sha, "size": size, "synced_at": time.time()}
                copied.append(rel)

            if prune:
                keep = set(rel_paths) - set(skipped.keys())
                for old_rel in sorted(set(self.manifest["files"].keys()) - keep):
                    old_dst = self.snapshot_dir / old_rel
                    if old_dst.is_file():
                        old_dst.unlink()
                    self.manifest["files"].pop(old_rel, None)
                    removed.append(old_rel)
        finally:
            if stage_dir.exists():
                shutil.rmtree(stage_dir, ignore_errors=True)
            if sync_lock_path.exists():
                try:
                    sync_lock_path.unlink()
                except OSError:
                    pass

        if copied or removed:
            self.manifest["revision"] = next_rev
        self.manifest["updated_at"] = time.time()
        self.manifest["local_drive_write_only"] = True  # Remote cloud replication verified separately
        txt_lines = [
            f"{meta['sha256']}  {rel}"
            for rel, meta in sorted(self.manifest["files"].items())
        ]
        txt_path = self.manifest_file.parent / "sync_manifest_sha256.txt"
        tmp_txt = txt_path.with_suffix(".txt.tmp")
        tmp_txt.write_text("\n".join(txt_lines) + ("\n" if txt_lines else ""), encoding="utf-8")
        os.replace(tmp_txt, txt_path)
        _atomic_json(self.manifest_file, self.manifest)
        return {
            "revision": self.manifest["revision"],
            "copied": copied,
            "unchanged": unchanged,
            "removed": removed,
            "skipped": skipped,
            "manifest_txt_sha256": hashlib.sha256(txt_path.read_bytes()).hexdigest(),
        }

    def validate_incoming_patch(self, patch_name: str) -> Tuple[bool, str]:
        """PC-side safety check on incoming patches before any manual/automated merge."""
        p = (self.patches_dir / patch_name).resolve()
        if not p.is_relative_to(self.patches_dir.resolve()) or not p.exists():
            return False, "Patch file not found or unsafe path"
        text = p.read_text(encoding="utf-8", errors="replace")
        for bad in ("cod25", "owner_token", "Bearer ", "bw_nexus_admin"):
            if bad in text:
                return False, f"Patch rejected by PC-side safety filter ({bad})"
        return True, "Patch passed PC-side safety validation"

    def record_ack(self, agent_id: str, revision: int, note: str = "") -> Dict[str, Any]:
        ack = {"agent_id": agent_id, "revision": revision, "note": note, "acked_at": time.time()}
        (self.acks_dir / f"{agent_id}_rev{revision}.json").write_text(json.dumps(ack, indent=2), encoding="utf-8")
        return ack


class MaterialEngineeringToolkit:
    """Operation Zero Red: native vs generated material diff, alpha/emissive validation, minimal proof generator."""

    @staticmethod
    def diff_generated_vs_native(native_mat: Dict[str, Any], generated_mat: Dict[str, Any]) -> Dict[str, Any]:
        diffs: Dict[str, Dict[str, Any]] = {}
        keys = ("technique_set", "shader", "alphaMode", "alphaCutoff", "doubleSided", "blendFunc", "emissiveTexture", "normalTexture")
        for k in keys:
            nv, gv = native_mat.get(k), generated_mat.get(k)
            if nv != gv:
                diffs[k] = {"native": nv, "generated": gv}
        native_deps = set(native_mat.get("textures", []))
        gen_deps = set(generated_mat.get("textures", []))
        return {
            "exact_match": len(diffs) == 0 and native_deps == gen_deps,
            "field_diffs": diffs,
            "missing_textures": sorted(native_deps - gen_deps),
            "extra_textures": sorted(gen_deps - native_deps),
            "proposed_patch": {k: v["native"] for k, v in diffs.items() if v["native"] is not None},
        }

    @staticmethod
    def build_minimal_material_proof(out_dir: Path, name: str, mode: str = "alpha_cutout") -> Dict[str, Any]:
        if mode not in ("alpha_cutout", "alpha_blend", "emissive"):
            raise ValueError(f"Unsupported proof mode: {mode}")
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        proof = {
            "name": name,
            "mode": mode,
            "alphaMode": "MASK" if mode == "alpha_cutout" else ("BLEND" if mode == "alpha_blend" else "OPAQUE"),
            "alphaCutoff": 0.5 if mode == "alpha_cutout" else None,
            "emissiveFactor": [1.0, 0.85, 0.4] if mode == "emissive" else [0.0, 0.0, 0.0],
            "status": "offline_proof_generated",
        }
        p = out / f"proof_{name}_{mode}.json"
        p.write_text(json.dumps(proof, indent=2), encoding="utf-8")
        proof["path"] = str(p)
        return proof


class NativeLoadingResearchToolkit:
    """Operation Zero Red: world asset dependency diff & server initialization stage tracker."""

    @staticmethod
    def diff_world_dependencies(native_assets: List[str], generated_assets: List[str]) -> Dict[str, Any]:
        nset, gset = set(native_assets), set(generated_assets)
        return {
            "complete": len(nset - gset) == 0,
            "missing_required": sorted(nset - gset),
            "extra_generated": sorted(gset - nset),
            "matched_count": len(nset & gset),
        }

    @staticmethod
    def validate_native_world(doc: Dict[str, Any]) -> Dict[str, Any]:
        """Callable hook for Codex: bw_native_contract.validate on a metadata
        declaration. Native loading stays RED: the 0xD8E46539 cause is
        unresolved and the stringtable route is refuted/unresolved, so this
        hook never upgrades a colour and provides no registration/bypass."""
        contract = _import_local("bw_native_contract")
        verdict = contract.validate(doc)
        return {"verdict": verdict, "native_status": "RED",
                "cause_status": "unresolved (0xD8E46539)",
                "stringtable_route": "refuted/unresolved",
                "note": "Metadata contract only; not a load, not registration, no colour move."}

    @staticmethod
    def trace_init_stages(experiment_id: str, completed_stages: List[str], crash_stage: Optional[str] = None, crash_evidence: str = "") -> Dict[str, Any]:
        return {
            "experiment_id": experiment_id,
            "completed_stages": list(completed_stages),
            "crash_stage": crash_stage,
            "crash_evidence": crash_evidence,
            "reached_playable": crash_stage is None and "script_init" in completed_stages,
            "recorded_at": time.time(),
        }


class BreakthroughTracker:
    """Operation Zero Red: structured RED/YELLOW/GREEN experiment tracker with duplicate-failure prevention."""

    def __init__(self, state_file: Path):
        self.state_file = Path(state_file)
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self.experiments: List[Dict[str, Any]] = []
        if self.state_file.exists():
            try:
                self.experiments = json.loads(self.state_file.read_text(encoding="utf-8"))
            except Exception:
                self.experiments = []

    def record_experiment(
        self,
        experiment_id: str,
        blocker_id: str,
        hypothesis: str,
        changed_variable: str,
        build_hash: str,
        expected_result: str,
        actual_result: str,
        status: str = "RED",
        crash_evidence: str = "",
        reproducible: bool = False,
    ) -> Tuple[bool, Dict[str, Any]]:
        if status not in ("RED", "YELLOW", "GREEN"):
            raise ValueError("status must be RED, YELLOW, or GREEN")
        # Prevent repeating an identical failed (blocker_id, changed_variable) without new evidence
        for prev in self.experiments:
            if prev["blocker_id"] == blocker_id and prev["changed_variable"] == changed_variable and prev["status"] == "RED" and status == "RED":
                return False, {"error": f"Duplicate failed experiment blocked ({blocker_id} / {changed_variable}); change variable or provide new evidence."}
        rec = {
            "experiment_id": experiment_id,
            "blocker_id": blocker_id,
            "hypothesis": hypothesis,
            "changed_variable": changed_variable,
            "build_hash": build_hash,
            "expected_result": expected_result,
            "actual_result": actual_result,
            "status": status,
            "crash_evidence": crash_evidence,
            "reproducible": bool(reproducible),
            "recorded_at": time.time(),
        }
        self.experiments.append(rec)
        _atomic_json(self.state_file, self.experiments)
        return True, rec


class UniversalConversionPipeline:
    """Unified offline workflow: DETECT -> IMPORT -> ANALYZE -> CONVERT -> OPTIMIZE -> VALIDATE -> PACKAGE.

    Reuses existing StudioHub components and maps directly to real Blackwing converters;
    never installs into cod25 or launches BO7.
    """

    CONVERTER_MAP = {
        "map": "tools/bo3_map_room_to_ff.py",
        "character": "tools/own_character.py",
        "weapon": "tools/bo3_gun_to_ff.py",
    }

    def __init__(self, hub: "BlackwingStudioHub"):
        self.hub = hub

    # Real synced entry points (verified in source, Rev19). Recipes are
    # explicit because the converters' inputs genuinely differ -- a map box,
    # a CAST weapon folder and a hero name cannot be invented from a GLB path.
    CONVERTER_ENTRYPOINTS = {
        "map": {"module": "bo3_map_room_to_ff", "function": "build",
                "required": ("glb", "folder", "lo", "hi", "origin", "out"),
                "optional": ("tris", "nmat", "cap", "surfs_per_model", "tris_per_model",
                             "skip", "shown", "bright", "maps", "detail", "sharp",
                             "light", "baked", "prio", "chunk", "chunk_from")},
        "character": {"module": "own_character", "function": "cmd_make",
                      "required": ("what",),
                      "optional": ("workers", "again", "build_zone")},
        "weapon": {"module": "bo3_gun_to_ff", "function": "build",
                   "required": ("src", "folder", "model", "out"),
                   "optional": ("shown", "author", "scale")},
    }

    def dispatch_converter(self, asset_type: str, recipe: Dict[str, Any]) -> Dict[str, Any]:
        """Actually invoke the synced converter for ``asset_type``, or fail
        closed naming what is missing. Never fakes a conversion: a missing
        core/import (Rev21 synced native_asset_bridge/bo3_character_to_ff/
        bo3_map_light/bw_acts_lock/bw_paths, so the three converters import;
        loader_contract still needs prepare_handoff, and PC data/executables
        are not in sync), a missing recipe
        field, or a converter exception is returned as a failure. The linker
        these converters may reach is PC-only and runs solely through
        custom_ff_core._run_locked; dispatch is NOT nested inside a hub job
        lock, so it cannot self-contend with the shared acts lock."""
        spec = self.CONVERTER_ENTRYPOINTS.get(asset_type)
        if spec is None or not isinstance(recipe, dict):
            return {"ok": False, "stage": "DISPATCH_BLOCKED", "dispatched": False,
                    "error": f"no converter for asset_type {asset_type!r} or recipe is not an object",
                    "known": sorted(self.CONVERTER_ENTRYPOINTS)}
        converter = self.CONVERTER_MAP[asset_type]
        base = {"converter": converter, "module": spec["module"],
                "entrypoint": f"{spec['module']}.{spec['function']}", "asset_type": asset_type}
        missing = [k for k in spec["required"] if recipe.get(k) is None]
        unknown = sorted(set(recipe) - set(spec["required"]) - set(spec["optional"]))
        if missing or unknown:
            return {**base, "ok": False, "stage": "DISPATCH_BLOCKED", "dispatched": False,
                    "missing_recipe_fields": missing, "unknown_recipe_fields": unknown,
                    "error": "explicit recipe required; fields are never invented"}
        # Authorization gate (Rev26 acceptance): every synced converter

        # reaches custom_ff_core.linker_build() directly, bypassing the

        # audit refusal in custom_ff_core.build() (native_asset_bridge

        # hard-codes execution_authorized=False). A complete recipe and

        # the owner token are not that authorization. Fail closed until

        # the integrator/owner resolves it in writing; never patch around it.

        return {**base, "ok": False, "stage": "DISPATCH_BLOCKED", "dispatched": False,

                "execution_authorized": False,

                "error": "linker authorization inconsistency unresolved: direct converters call linker_build() without the audit gate; no conversion ran"}

        if not (TOOLS_ROOT / f"{spec['module']}.py").is_file():
            return {**base, "ok": False, "stage": "DISPATCH_BLOCKED", "dispatched": False,
                    "missing_core": f"{spec['module']}.py",
                    "error": f"converter core {converter} absent beside the hub"}
        try:
            module = _import_local(spec["module"])
        except ModuleNotFoundError as e:
            return {**base, "ok": False, "stage": "DISPATCH_BLOCKED", "dispatched": False,
                    "missing_import": e.name,
                    "error": f"{converter} cannot import {e.name!r} (absent from sync); no conversion ran"}
        except Exception as e:
            return {**base, "ok": False, "stage": "DISPATCH_BLOCKED", "dispatched": False,
                    "error": f"{converter} import failed: {type(e).__name__}: {str(e)[:200]}"}
        fn = getattr(module, spec["function"], None)
        if not callable(fn):
            return {**base, "ok": False, "stage": "DISPATCH_BLOCKED", "dispatched": False,
                    "error": f"{base['entrypoint']} is not callable in the synced module"}
        kwargs = {k: recipe[k] for k in spec["required"] + spec["optional"] if k in recipe}
        try:
            result = fn(**kwargs)
        except Exception as e:
            return {**base, "ok": False, "stage": "CONVERTER_FAILED", "dispatched": True,
                    "error": f"{type(e).__name__}: {str(e)[:300]}"}
        # own_character.cmd_make returns (made, bad): partial failure is failure.
        if asset_type == "character" and isinstance(result, tuple) and len(result) == 2 and result[1]:
            return {**base, "ok": False, "stage": "CONVERTER_FAILED", "dispatched": True,
                    "error": f"characters not made: {dict(list(result[1].items())[:8]) if isinstance(result[1], dict) else result[1]}",
                    "made": [str(x.get('idx', x)) if isinstance(x, dict) else str(x) for x in result[0]]}
        return {**base, "ok": True, "stage": "CONVERTER_RAN", "dispatched": True,
                "result": str(result)[:500],
                "note": "Converter ran offline on this machine; not installed, not gameplay-verified."}

    def _fidelity_report(self, job_id, src, out_glb, map_id, asset_type, opt,
                         discovered, animation, provenance) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """Real bw_conversion_fidelity/1 report (replaces Rev19's shallow
        summary), built from the source/output GLB documents and validated by
        the Wave4 module, including its animation/lossless external hooks."""
        fid = _import_local("bw_conversion_fidelity")
        _, sdoc = _read_glb_doc(src); _, odoc = _read_glb_doc(out_glb)
        plural = {"map": "maps", "character": "characters", "weapon": "weapons"}.get(asset_type, "props")
        subject_id = f"{asset_type}:{map_id}"
        source_inv, output_inv, ledger = [], [], []

        def _mat_props(m):
            ef = m.get("emissiveFactor") or []
            return {"alpha": str(m.get("alphaMode", "OPAQUE")).lower(),
                    "emissive": bool(m.get("emissiveTexture")) or any(
                        isinstance(x, (int, float)) and x for x in ef),
                    "name": str(m.get("name", ""))}
        source_inv.append({"id": subject_id, "category": plural, "hash": _sha256_file(src),
                           "properties": {}, "metrics": {"triangles": opt["before"]["triangles"],
                                                          "vertex_count": opt["before"]["vertex_count"]}})
        output_inv.append({"id": subject_id + ":out", "source_id": subject_id, "category": plural,
                           "properties": {}, "metrics": {"triangles": opt["after"]["triangles"],
                                                          "vertex_count": opt["after"]["vertex_count"]}})
        if (opt["after"]["triangles"] < opt["before"]["triangles"]
                or opt["after"]["vertex_count"] < opt["before"]["vertex_count"]):
            ledger.append({"asset_id": subject_id, "category": plural, "classification": "degraded",
                           "reason": f"gltfpack preset {opt['preset']} simplification "
                                     f"{opt['before']['triangles']}->{opt['after']['triangles']} triangles"})
        for label, items_s, items_o, cat, props in (
                ("material", sdoc.get("materials", []), odoc.get("materials", []), "materials", _mat_props),
                ("texture", sdoc.get("textures", []), odoc.get("textures", []), "textures", lambda t: {})):
            for i, item in enumerate(items_s):
                iid = f"{label}:{i}"
                source_inv.append({"id": iid, "category": cat, "properties": props(item), "metrics": {"items": 1}})
                if i < len(items_o):
                    output_inv.append({"id": iid + ":out", "source_id": iid, "category": cat,
                                       "properties": props(items_o[i]), "metrics": {"items": 1}})
        clips = []
        if animation.get("payload"):
            clips = animation["payload"]["source"].get("clips", [])
            out_ids = {c.get("id") for c in animation["payload"]["converted"].get("clips", [])}
            for c in clips:
                iid = f"animation:{c.get('id')}"
                source_inv.append({"id": iid, "category": "animations", "properties": {}, "metrics": {"items": 1}})
                if c.get("id") in out_ids:
                    output_inv.append({"id": iid + ":out", "source_id": iid, "category": "animations",
                                       "properties": {}, "metrics": {"items": 1}})
        rigged = asset_type in ("character", "weapon") or bool(discovered.get("skinned_mesh_detected"))
        cats = {}
        for c in fid.CATEGORIES:
            n = sum(1 for i in source_inv if i["category"] == c)
            if c in (plural, "materials", "textures") or (c == "animations" and rigged) \
                    or (asset_type == "map" and c in ("collision", "navigation")):
                cats[c] = {"applicable": True}
                if not n:
                    cats[c]["empty_reason"] = ("caller boolean only; not inventoried or inspected by the GLB lane"
                                               if c in ("collision", "navigation")
                                               else "none present in the source GLB / no animation manifest supplied")
            else:
                cats[c] = {"applicable": False,
                           "reason": "not carried or inspected by the offline GLB lane; unknown, not evidence"}
        deps = [{"id": "source_glb", "category": plural, "required": True, "status": "found",
                 "resolved_ref": "sha256:" + _sha256_file(src)}]
        for i, ref in enumerate(discovered.get("dependency_refs", [])):
            deps.append({"id": f"glb_uri:{i}:{ref['uri']}", "category": "textures", "required": True,
                         "status": "found", "resolved_ref": ref["path"]})
        skeletons = []
        if rigged:
            if animation.get("payload"):
                bones = animation["payload"]["converted"].get("skeleton", {}).get("bones", [])
                skeletons.append({"asset_id": subject_id, "required": True,
                                  "status": "valid" if animation.get("ok") else "invalid",
                                  "bones": [{"id": b.get("id"), "parent": b.get("parent")} for b in bones],
                                  "errors": [] if animation.get("ok") else list(animation.get("errors", []))[:8]})
            else:
                skeletons.append({"asset_id": subject_id, "required": True, "status": "unknown",
                                  "errors": ["no animation manifest; a caller boolean is not skeleton evidence"]})
        external, required = {}, []
        if animation.get("payload"):
            external["animation"] = animation["payload"]; required.append("animation")
        if opt.get("lossless_payload"):
            external["geometry"] = opt["lossless_payload"]; required.append("lossless_geometry")
        report = {
            "schema": fid.SCHEMA, "run_id": job_id, "stage": "converted", "provenance": provenance,
            "subject": {"id": map_id, "kind": plural},
            "converter": {"name": "blackwing_studio_hub.run_offline_glb_conversion (gltfpack GLB lane; "
                                   "map/character/weapon converter dispatch is dispatch_converter)",
                          "source_hash": _sha256_file(Path(__file__))},
            "evidence": {"state": "offline", "tester": None, "date": None,
                         "build_hash": None, "artifacts": []},
            "categories": cats,
            "preflight": {"checked_before_start": True, "discovery_complete": True,
                          "scope": "GLB image/buffer URIs only; collision/nav/sound discovery does not exist in sync",
                          "checked_categories": [c for c, v in cats.items() if v["applicable"]],
                          "dependencies": deps},
            "source_inventory": source_inv, "output_inventory": output_inv,
            "loss_ledger": ledger, "material_substitutions": [], "skeletons": skeletons,
            "package": {"required_files": [Path(out_glb).name],
                        "files": [{"path": Path(out_glb).name, "sha256": _sha256_file(out_glb)}]},
            "required_validators": required, "external": external, "claimed_classification": None,
        }
        return report, fid.validate_report(report, validator_paths=[TOOLS_ROOT])

    def discover_dependencies(self, src_path: Path, asset_type: str = "map") -> Dict[str, Any]:
        """Auto-detect source game, target converter script, skinned rigs, and missing dependencies."""
        p = Path(src_path)
        if not p.exists():
            return {"ok": False, "error": f"Path not found: {p}", "missing_dependencies": [str(p)]}
        low = str(p).lower()
        source_game = "BO3" if ("bo3" in low or "zm_" in low or "giant" in low or "kino" in low) else ("WaW" if "waw" in low else "unknown")
        converter = self.CONVERTER_MAP.get(asset_type, "tools/custom_ff_core.py")
        missing: List[str] = []
        evidence_inspection: Dict[str, Any] = {
            "skeleton": {"status": "unknown", "skins": 0, "joints": 0, "skinning_attributes": []},
            "collision": {"status": "unknown", "reason": "no collision producer/inspector in sync; caller boolean is attestation, not evidence"},
            "spawns": {"status": "unknown", "reason": "no spawn/navigation producer/inspector in sync; caller boolean is attestation, not evidence"}}
        dependency_refs: List[Dict[str, Any]] = []
        skinned = False
        mat_summary: Dict[str, int] = {}
        if p.is_file() and p.suffix.lower() == ".glb":
            try:
                raw = p.read_bytes()
                clen, _ = struct.unpack_from("<II", raw, 12)
                doc = json.loads(raw[20 : 20 + clen].decode("utf-8"))
                skinned = bool(doc.get("skins"))
                _attrs = sorted({k for m in doc.get("meshes", []) for pr in m.get("primitives", [])
                                 for k in pr.get("attributes", {}) if k.startswith(("JOINTS", "WEIGHTS"))})
                evidence_inspection["skeleton"] = {
                    "status": "skins_present" if skinned else "no_skins_in_glb",
                    "skins": len(doc.get("skins", [])),
                    "joints": sum(len(sk.get("joints", [])) for sk in doc.get("skins", [])),
                    "skinning_attributes": _attrs,
                    "note": "presence only; bones/weights truth is the animation-manifest gate, not this count"}
                mat_summary = MaterialCompatibilityCenter.inspect_glb_materials(p)["class_counts"]
                from urllib.parse import unquote, urlparse
                for kind in ("images", "buffers"):  # buffers were unchecked before
                    for item in doc.get(kind, []):
                        uri = item.get("uri") if isinstance(item, dict) else None
                        if not uri or str(uri).startswith("data:"):
                            continue
                        parsed = urlparse(str(uri))
                        if parsed.scheme or parsed.netloc or Path(unquote(str(uri))).is_absolute():
                            missing.append(f"{kind}:{uri} (external/absolute URI refused)")
                            continue
                        target = (p.parent / unquote(str(uri)))
                        if target.is_file():
                            dependency_refs.append({"kind": kind, "uri": str(uri), "path": str(target)})
                        else:
                            missing.append(str(uri))
            except Exception as e:
                return {"ok": False, "error": f"GLB parse error: {e}"}
        elif p.is_dir():
            has_mat = any(p.glob("*.materials.json")) or any(p.glob("materials.json"))
            if not has_mat:
                missing.append("materials.json")
        return {
            "ok": not missing,
            "path": str(p),
            "source_game": source_game,
            "asset_type": asset_type,
            "target_converter": converter,
            "converter_exists": (TOOLS_ROOT.parent / converter).exists(),
            "converter_entrypoint": (f"{self.CONVERTER_ENTRYPOINTS[asset_type]['module']}."
                                     f"{self.CONVERTER_ENTRYPOINTS[asset_type]['function']}"
                                     if asset_type in self.CONVERTER_ENTRYPOINTS else None),
            "converter_import_checked": False,  # import happens in dispatch_converter, not discovery
            "dependency_refs": dependency_refs,
            "skinned_mesh_detected": skinned,
            "evidence_inspection": evidence_inspection,
            "animation_preservation_required": bool(skinned or asset_type in ("character", "weapon")),
            "materials": mat_summary,
            "missing_dependencies": missing,
            "recommended_preset": recommend_optimization_preset(asset_type=("character" if skinned else asset_type))["preset"],
        }

    def extract_asset_evidence(self, src_glb: Path) -> Dict[str, Any]:
        """Rev20 direct GLB inspection, hardened and advisory only.

        Genuinely inspected: TEXCOORD_0 presence, skins with joints,
        animations, and full SHA-256 of resolvable embedded/local images.
        Collision/spawn node names and sibling filenames are HINTS, not
        evidence: has_collision/has_spawns stay None (unknown) and never
        satisfy a gate. Skin presence likewise never replaces the explicit
        has_skeleton=True + animation-manifest gates. Malformed indices,
        out-of-range bufferViews and external/escaping URIs are recorded as
        unresolved, never crashed on or silently hashed."""
        from urllib.parse import unquote, urlparse
        p = Path(src_glb)
        raw, doc = _read_glb_doc(p)  # validates magic + JSON chunk
        def _list(v):
            return v if isinstance(v, list) else []
        def _int(v):
            return v if isinstance(v, int) and not isinstance(v, bool) else None
        nodes = [n for n in _list(doc.get("nodes")) if isinstance(n, dict)]
        names = [str(n.get("name")) for n in nodes if n.get("name") is not None]
        has_uvs = any("TEXCOORD_0" in (prim.get("attributes") or {})
                      for mesh in _list(doc.get("meshes")) if isinstance(mesh, dict)
                      for prim in _list(mesh.get("primitives")) if isinstance(prim, dict)
                      and isinstance(prim.get("attributes"), dict))
        # BIN chunk, only if the header actually declares one in range.
        clen, _ = struct.unpack_from("<II", raw, 12)
        bin_off, bin_len = None, 0
        hdr = 20 + clen
        if hdr + 8 <= len(raw):
            blen, btype = struct.unpack_from("<II", raw, hdr)
            if btype == 0x004E4942 and hdr + 8 + blen <= len(raw):
                bin_off, bin_len = hdr + 8, blen
        bviews, images = _list(doc.get("bufferViews")), _list(doc.get("images"))
        hashes: List[str] = []
        unresolved: List[Dict[str, Any]] = []
        for i, img in enumerate(images):
            if not isinstance(img, dict):
                unresolved.append({"image": i, "reason": "not an object"}); continue
            if img.get("bufferView") is not None:
                bv_idx = _int(img.get("bufferView"))
                bv = bviews[bv_idx] if bv_idx is not None and 0 <= bv_idx < len(bviews) else None
                off = _int(bv.get("byteOffset", 0)) if isinstance(bv, dict) else None
                ln = _int(bv.get("byteLength")) if isinstance(bv, dict) else None
                buf = _int(bv.get("buffer", 0)) if isinstance(bv, dict) else None
                if (bin_off is None or buf != 0 or off is None or ln is None
                        or off < 0 or ln <= 0 or off + ln > bin_len):
                    unresolved.append({"image": i, "reason": "bufferView invalid/out of BIN range"})
                else:
                    hashes.append(hashlib.sha256(raw[bin_off+off:bin_off+off+ln]).hexdigest())
                continue
            uri = img.get("uri")
            if not isinstance(uri, str) or not uri or uri.startswith("data:"):
                unresolved.append({"image": i, "reason": "no resolvable uri/bufferView"}); continue
            parsed = urlparse(uri)
            rel = Path(unquote(uri))
            if parsed.scheme or parsed.netloc or rel.is_absolute():
                unresolved.append({"image": i, "reason": "external/absolute URI refused"}); continue
            root = p.parent.resolve(); target = (root / rel).resolve()
            if root != target and root not in target.parents:
                unresolved.append({"image": i, "reason": "URI escapes asset directory"}); continue
            if not target.is_file():
                unresolved.append({"image": i, "reason": "local image missing"}); continue
            hashes.append(hashlib.sha256(target.read_bytes()).hexdigest())
        siblings = sorted(q.name for q in p.parent.iterdir() if q.is_file()) if p.parent.is_dir() else []
        hint = lambda words, pats: sorted(
            [f"node:{n}" for n in names if any(w in n.lower() for w in words)]
            + [f"file:{n}" for n in siblings if any(w in n.lower() for w in pats)])
        return {
            "has_skeleton": any(isinstance(sk, dict) and bool(_list(sk.get("joints")))
                                for sk in _list(doc.get("skins"))),
            "has_animations": bool(_list(doc.get("animations"))),
            "has_uvs": has_uvs,
            "has_collision": None,  # unknown: no collision inspector in sync
            "has_spawns": None,     # unknown: no spawn/navigation inspector
            "collision_hints": hint(("collision", "clip"), ("collision",)),
            "spawn_hints": hint(("spawn",), ("spawn", "imp_")),
            "texture_hashes": hashes,  # full SHA-256 (Rev20 truncated to 16 hex)
            "image_count": len(images),
            "texture_hashes_complete": not unresolved,
            "unresolved_images": unresolved,
            "note": "Advisory inspection only; name/filename hints and skin "
                    "presence never satisfy collision/spawn/skeleton gates.",
        }

    def run_offline_glb_conversion(
        self,
        job_id: str,
        src_glb: Path,
        map_id: str,
        asset_type: str = "map",
        preset: str = "Automatic",
        workspace_root: Optional[Path] = None,
        has_collision: bool = False,
        has_spawns: bool = False,
        has_skeleton: Optional[bool] = None,
        gltfpack_path: Path = DEFAULT_GLTFPACK,
        animation_source: Any = None,
        animation_converted: Any = None,
        lossless_mesh: Any = None,
        provenance: str = "verified",
    ) -> Dict[str, Any]:
        """GLB optimize/validate/package lane. It does NOT claim to be the
        map/character/weapon converter -- that is dispatch_converter() with an
        explicit recipe. Animation manifests (bw_animation_manifest/1 dicts or
        JSON paths) are compared here; rigged assets without them fail the
        fidelity skeleton gate, because a boolean is not skeleton evidence."""
        # Fail closed: collision/spawns/skeleton are caller-supplied evidence,
        # never assumed. Unknown skeleton on a rigged asset is a failure.
        if asset_type in ("character", "weapon") and has_skeleton is not True:
            has_skeleton = False
        src = Path(src_glb)
        if not src.exists():
            return {"ok": False, "stage": "DETECT", "error": f"Source asset not found: {src}"}
        # Evidence types fail fast, before any optimizer runs: only the JSON
        # boolean True is evidence ("false", "true", 1, None are not).
        _issues = []
        if asset_type == "map" and has_collision is not True:
            _issues.append("Independent collision mesh missing or unverified")
        if asset_type == "map" and has_spawns is not True:
            _issues.append("Spawn/navigation validation missing or unverified")
        if asset_type in ("character", "weapon") and has_skeleton is not True:
            _issues.append("Missing or unknown skeleton/bone compatibility verification (explicit True required)")
        if _issues:
            return {"ok": False, "stage": "VALIDATE",
                    "validation": {"offline_gate_passed": False, "issues": _issues}}
        discovered = self.discover_dependencies(src, asset_type=asset_type)
        if not discovered.get("ok") or discovered.get("missing_dependencies"):
            return {"ok": False, "stage": "DETECT", "error": "Missing or unparsable dependencies", "dependencies": discovered}
        ws = workspace_root or (self.hub.state_dir / "conversion_workspaces")
        job = self.hub.builds.enqueue(job_id, asset_type, map_id, experiment_id=job_id, workspace_root=ws)
        started = self.hub.builds.try_start(job_id)
        if started["state"] != "running":
            return {"ok": False, "stage": "RESOURCE_OR_LOCK_GATE", "error": started["reason"], "job": started}
        out_dir = Path(job["dirs"]["output_dir"])
        _snap_dir = Path(job["dirs"]["temp_dir"]) / "pre_run_output_snapshot"
        _baseline: Dict[str, str] = {}
        try:
            _rec = _import_local("bw_recovery_wave4")
            _baseline = _rec.snapshot(out_dir, _snap_dir)
            def _check_cancel():
                if self.hub.builds.jobs[job_id].get("cancel_requested"):
                    raise RuntimeError("cancelled by request")
            _check_cancel()
            self.hub.builds.update_stage(job_id, "ANALYZE", 20.0)
            mats = MaterialCompatibilityCenter.inspect_glb_materials(src)
            asset_evidence = self.extract_asset_evidence(src)  # advisory; gates above already decided
            out_glb = Path(job["dirs"]["output_dir"]) / f"{map_id}_{preset.lower()}.glb"
            _check_cancel()
            self.hub.builds.update_stage(job_id, "OPTIMIZE", 55.0)
            def _record_child(pid, _jid=job_id):
                self.hub.builds.jobs[_jid]["child_pid"] = pid
                self.hub.builds._save()
            opt = optimize_glb_with_preset(src, out_glb, preset=preset, gltfpack_path=gltfpack_path, perf_center=None, map_id=map_id, asset_type=asset_type, lossless_mesh=lossless_mesh, on_child=_record_child)
            # Animation preservation, called from the conversion path.
            animation: Dict[str, Any] = {"called": False, "status": "unknown",
                                         "reason": "no bw_animation_manifest/1 pair supplied"}
            if animation_source is not None or animation_converted is not None:
                if animation_source is None or animation_converted is None:
                    raise ValueError("animation_source and animation_converted must be supplied together")
                _ap = _import_local("bw_animation_preservation")
                _src_m = _load_json_arg(animation_source, "animation_source")
                _conv_m = _load_json_arg(animation_converted, "animation_converted")
                _cmp = _ap.compare(_src_m, _conv_m)
                animation = {"called": True, "status": _cmp["classification"], **_cmp,
                             "payload": {"source": _src_m, "converted": _conv_m}}
            _check_cancel()
            self.hub.builds.update_stage(job_id, "VALIDATE", 80.0)
            val = AdvancedValidationGate.validate(src, out_glb, asset_type=asset_type, has_collision=has_collision, has_spawns=has_spawns, has_skeleton=has_skeleton)
            if not val["offline_gate_passed"]:
                self.hub.builds.finish(job_id, success=False, reason="; ".join(val["issues"]))
                return {"ok": False, "stage": "VALIDATE", "validation": val,
                        "animation_preservation": {k: v for k, v in animation.items() if k != "payload"},
                        "lossless_geometry": opt["lossless_geometry"], "job": self.hub.builds.jobs[job_id]}
            fidelity, fidelity_verdict = self._fidelity_report(
                job_id, src, out_glb, map_id, asset_type, opt, discovered, animation, provenance)
            fidelity_path = out_dir / f"{job_id}.fidelity.json"
            _atomic_json(fidelity_path, fidelity)
            if not fidelity_verdict["ok"]:
                self.hub.builds.finish(job_id, success=False,
                                       reason="fidelity: " + "; ".join(e["code"] for e in fidelity_verdict["errors"]))
                return {"ok": False, "stage": "VALIDATE", "validation": val,
                        "fidelity_report": fidelity, "fidelity_verdict": fidelity_verdict,
                        "fidelity_path": str(fidelity_path),
                        "animation_preservation": {k: v for k, v in animation.items() if k != "payload"},
                        "lossless_geometry": opt["lossless_geometry"], "job": self.hub.builds.jobs[job_id]}
            # Performance is recorded only after the full gate passes.
            a = opt["after"]
            self.hub.performance.record(map_id=map_id, build_version=job_id, preset=opt["preset"],
                triangles=a["triangles"], vertex_count=a["vertex_count"], surface_count=a["surface_count"],
                material_count=a["material_count"], draw_calls=None, lod_available=None,
                measurement_type="offline_estimate", source=f"gltfpack:{Path(gltfpack_path).name}")
            _check_cancel()
            self.hub.builds.update_stage(job_id, "PACKAGE", 95.0)
            archived = self.hub.vault.archive_build(job_id, map_id, out_glb, {"preset": opt["preset"], "asset_type": asset_type}, verified_gameplay=False)
            self.hub.builds.finish(job_id, success=True)
            _result = {
                "ok": True,
                "stage": "GLB_OPTIMIZED_OFFLINE",
                "compiled_bo7_package": False,
                "preset_used": opt["preset"],
                "before": opt["before"],
                "after": opt["after"],
                "materials": mats["class_counts"],
                "validation": val,
                "vault_sha256": archived["sha256"],
                "fidelity_report": fidelity, "fidelity_verdict": fidelity_verdict,
                "fidelity_path": str(fidelity_path),
                "animation_preservation": {k: v for k, v in animation.items() if k != "payload"},
                "lossless_geometry": opt["lossless_geometry"],
                "converter_dispatched": False,
                "converter_note": "GLB lane only; call dispatch_converter(asset_type, recipe) for the real converter",
                "job": self.hub.builds.jobs[job_id],
                "owner_approval_required_for_install": True,
                "evidence_inspection": discovered.get("evidence_inspection"),
                "asset_evidence": asset_evidence,
            }
            _result["result_path"] = str(out_dir.parent / "conversion_result.json")
            _atomic_json(Path(_result["result_path"]), _result)
            return _result
        except Exception as e:
            # Genuine recovery caller: classify, then roll the job output dir
            # back to the pre-run snapshot with bw_recovery_wave4 (partial
            # files displaced to quarantine, never deleted, byte-compared).
            # executed=True ONLY when files actually moved AND the rollback
            # verified; no partial output is a no-op, never an executed repair.
            err = str(e)[:300]
            self.hub.builds.finish(job_id, success=False, reason=err)
            cls = self.hub.recovery.classify_failure(err)
            try:
                _rec = _import_local("bw_recovery_wave4")
                if _snap_dir.is_dir():
                    _rb = _rec.rollback(out_dir, _snap_dir, _baseline,
                                        Path(job["dirs"]["temp_dir"]) / "quarantine_displaced")
                    rep = {"executed": bool(_rb["displaced_not_deleted"]) and bool(_rb["byte_identical"]),
                           "status": "rolled_back_verified" if _rb["displaced_not_deleted"] else "no_partial_output",
                           "repair_claimed": False, "rollback": _rb,
                           "note": "containment/rollback only; the conversion still failed"}
                else:
                    rep = {"executed": False, "status": "no_snapshot", "repair_claimed": False}
            except Exception as _re:  # recovery must never mask the original error
                rep = {"executed": False, "status": "recovery_error", "error": str(_re)[:200]}
            _cancelled = bool(self.hub.builds.jobs[job_id].get("cancel_requested"))
            _result = {"ok": False, "stage": "CANCELLED" if _cancelled else "ERROR", "error": err,
                       "recovery_classification": cls, "recovery_action": rep,
                       "tree_death_confirmed": self.hub.builds.jobs[job_id].get("tree_death_confirmed"),
                       "job": self.hub.builds.jobs[job_id]}
            try:
                _result["result_path"] = str(out_dir.parent / "conversion_result.json")
                _atomic_json(Path(_result["result_path"]), _result)
            except Exception:
                _result["result_path"] = None
            return _result

    def prepare_bo7_linker_inputs(
        self,
        job_id: str,
        src_glb: Path,
        asset_name: str,
        asset_type: str = "weapon",
        workspace_root: Optional[Path] = None,
    ) -> Dict[str, Any]:
        """Inventory a GLB for a possible future converter run (Rev23 name kept).

        This does NOT produce linker inputs any synced converter consumes:
        bo3_gun_to_ff takes a CAST folder, own_character a hero name, and
        bo3_map_room_to_ff a GrayWolf GLB + .materials.json + images, and
        each writes its own textures/materials.json (with albedo/normal/
        roughness/occlusion paths) internally. Nothing here copies the GLB
        or textures, invents a recipe, assigns alpha/techset, authorizes
        execution, or runs a converter/linker. Source material classes are
        preserved verbatim; readiness is always False while the
        native_asset_bridge audit vs direct linker_build inconsistency is
        unresolved and no explicit recipe/consumer exists.
        """
        src = Path(src_glb)
        if asset_type not in self.CONVERTER_MAP:
            return {"ok": False, "stage": "DETECT",
                    "error": f"no converter for asset_type {asset_type!r}",
                    "known": sorted(self.CONVERTER_MAP),
                    "compiled_bo7_package": False, "execution_authorized": False}
        if not src.is_file():
            cls = self.hub.recovery.classify_failure(f"missing dependency: file not found {src}")
            rep = self.hub.recovery.execute_safe_repair(cls["signature"])
            return {"ok": False, "stage": "DETECT", "error": f"Source not found: {src}",
                    "recovery_classification": cls, "recovery_action": rep,
                    "compiled_bo7_package": False, "execution_authorized": False}
        try:
            mats = MaterialCompatibilityCenter.inspect_glb_materials(src)
            ev = self.extract_asset_evidence(src)
        except Exception as e:
            return {"ok": False, "stage": "DETECT",
                    "error": f"GLB inspection failed: {str(e)[:200]}",
                    "compiled_bo7_package": False, "execution_authorized": False}
        ws = workspace_root or (self.hub.state_dir / "bo7_linker_inputs")
        try:
            job = self.hub.builds.enqueue(job_id, asset_type, asset_name,
                                          experiment_id=job_id, workspace_root=ws)
        except ValueError as e:
            return {"ok": False, "stage": "DETECT", "error": str(e),
                    "compiled_bo7_package": False, "execution_authorized": False}
        out_dir = Path(job["dirs"]["output_dir"])
        rows, blockers = [], [
            "no explicit converter recipe supplied; fields are never invented",
            "no synced converter consumes this inventory; converters write their own linker materials/textures",
            "linker authorization inconsistency unresolved (native_asset_bridge audit vs direct linker_build)",
            "source GLB/textures not copied; inventory is not a package",
        ]
        if asset_type in ("weapon", "character"):
            blockers.append(f"{asset_type} converter does not take a GLB path "
                            "(CAST folder / hero name respectively)")
        if not mats["materials"]:
            blockers.append("GLB declares no materials")
        if ev.get("unresolved_images"):
            blockers.append("unresolved GLB images: " + json.dumps(ev["unresolved_images"])[:300])
        for m in mats["materials"]:
            unsupported = [c for c in m["classes"]
                           if c in ("alpha_blend", "alpha_cutout", "emissive", "decal",
                                    "lightmap", "unsupported_shader")]
            if unsupported:
                blockers.append(f"material {m['name']!r} has unproven classes {unsupported}; "
                                "never relabel opaque")
            rows.append({"name": m["name"],
                         "source_alpha_mode": str((m.get("preserved_source") or {}).get("alphaMode", "OPAQUE")).upper(),
                         "source_classes": m["classes"], "warnings": m["warnings"],
                         "linker_alpha": None, "linker_techset": None})
        mat_path = out_dir / "material_inventory.json"
        _atomic_json(mat_path, {"schema": "bw_glb_material_inventory/1", "materials": rows})
        manifest = {
            "schema": "bw_glb_linker_input_inventory/1",
            "job_id": job_id, "asset_name": asset_name, "asset_type": asset_type,
            "target_converter": self.CONVERTER_MAP[asset_type],
            "source_glb": str(src.resolve()),
            "source_sha256": hashlib.sha256(src.read_bytes()).hexdigest(),
            "material_inventory": str(mat_path.resolve()),
            "material_inventory_sha256": hashlib.sha256(mat_path.read_bytes()).hexdigest(),
            "evidence": ev, "blockers": blockers,
            "compiled_bo7_package": False,
            "ready_for_authorized_linker": False,
            "execution_authorized": False,
        }
        mf_path = out_dir / "bo7_linker_input_manifest.json"
        _atomic_json(mf_path, manifest)
        self.hub.builds.finish(job_id, success=True)
        return {"ok": True, "stage": "GLB_LINKER_INPUT_INVENTORY_ONLY",
                "compiled_bo7_package": False, "execution_authorized": False,
                "ready_for_authorized_linker": False,
                "manifest_path": str(mf_path), "manifest": manifest}

    def run_offline_conversion_proof(
        self,
        job_id: str,
        source_glb: Path,
        asset_name: str,
        asset_type: str = "weapon",
        resource_snapshot: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Run authorized offline conversion stages with real resource measurement and fail-closed verdicts.

        Never uses hardcoded resource snapshots in production, never returns unconditional ok: True,
        and never invokes bo7-linker.exe, acts.exe, or live game installation.
        """
        prep = self.prepare_bo7_linker_inputs(job_id, source_glb, asset_name, asset_type=asset_type)
        if not prep.get("ok"):
            return prep

        import bw_conversion_fidelity as _cf

        mf = prep["manifest"]
        out_dir = Path(prep["manifest_path"]).parent
        src_path = Path(mf["source_glb"])
        _, glb_json = _read_glb_doc(src_path)

        # 0. Real host resource measurement (BW-A08: fail closed if unavailable)
        res_snap = resource_snapshot if resource_snapshot is not None else measure_system_resources(out_dir)
        if not res_snap.get("measured", resource_snapshot is not None):
            return {
                "ok": False,
                "stage": "RESOURCE_MEASUREMENT_UNAVAILABLE",
                "error": res_snap.get("error", "Host resource measurements unavailable"),
                "compiled_bo7_package": False,
                "execution_authorized": False,
                "ready_for_authorized_linker": False,
            }

        # 1. Tool SHA-256 provenance
        tool_hashes: Dict[str, str] = {}
        for mod_file in (
            Path(__file__),
            TOOLS_ROOT / "custom_ff_core.py",
            TOOLS_ROOT / "bw_conversion_fidelity.py",
            TOOLS_ROOT / "bw_animation_preservation.py",
            TOOLS_ROOT / "bw_lossless_geometry.py",
        ):
            if mod_file.is_file():
                tool_hashes[mod_file.name] = hashlib.sha256(mod_file.read_bytes()).hexdigest()
        if DEFAULT_GLTFPACK.is_file():
            tool_hashes["gltfpack.exe"] = hashlib.sha256(DEFAULT_GLTFPACK.read_bytes()).hexdigest()

        # 2. Animation preservation manifest from actual source GLB
        anims = glb_json.get("animations") or []
        skins = glb_json.get("skins") or []
        anim_manifest = {
            "schema": "bw_animation_preservation_manifest/1",
            "source_glb": mf["source_glb"],
            "source_sha256": mf["source_sha256"],
            "animation_count": len(anims),
            "animation_names": [a.get("name", f"anim_{i}") for i, a in enumerate(anims)],
            "skin_count": len(skins),
            "joint_counts": [len(s.get("joints") or []) for s in skins],
            "status": "no_animation_clips_not_proven" if not anims else "red_native_bo7_anim_unproven",
            "animation_preservation_established": False,
            "native_bo7_anim_proven": False,
        }
        anim_path = out_dir / "animation_preservation_manifest.json"
        _atomic_json(anim_path, anim_manifest)

        # 3. Universal collision schema validation (never claim preservation without before/after collision data)
        collision_report = {
            "schema": "bw_universal_collision_validation/1",
            "asset_name": asset_name,
            "asset_type": asset_type,
            "source_sha256": mf["source_sha256"],
            "mesh_count": len(glb_json.get("meshes") or []),
            "collision_source_present": False,
            "independent_collision_preserved": None,
            "collision_preservation_established": False,
            "live_bo7_collision_verified": False,
            "status": "unverified_no_collision_data",
            "notes": "Static GLB without independent collision data does not establish collision preservation; before/after collision evidence is required.",
        }
        collision_path = out_dir / "universal_collision_validation.json"
        _atomic_json(collision_path, collision_report)

        # 4. Complete conversion recipe + rollback metadata
        recipe = {
            "schema": "bw_conversion_recipe/1",
            "job_id": job_id,
            "asset_name": asset_name,
            "asset_type": asset_type,
            "target_converter": mf["target_converter"],
            "source_glb": mf["source_glb"],
            "source_sha256": mf["source_sha256"],
            "tool_hashes": tool_hashes,
            "authorized_stages_executed": ["inspect_source", "classify_materials", "animation_manifest", "collision_schema_check"],
            "blocked_stages": ["linker_build", "acts_compile", "live_install"],
            "rollback": {
                "source_mutated": False,
                "live_game_touched": False,
                "staging_dir": str(out_dir.resolve()),
            },
        }
        recipe_path = out_dir / "conversion_recipe.json"
        _atomic_json(recipe_path, recipe)

        # 5. Execute actual fidelity & geometry validators and derive ok strictly from outcomes
        executed_validators: Dict[str, Any] = {}
        failures: List[str] = []
        opt_glb_path = out_dir / f"{asset_name}_offline_optimized.glb"
        if DEFAULT_GLTFPACK.is_file():
            opt_jid = f"{job_id}_opt"
            self.hub.builds.enqueue(opt_jid, asset_type, asset_name)
            opt_res = self.hub.builds.run_structured_operation(
                opt_jid,
                "gltfpack_optimize",
                {"input_glb": str(src_path), "output_glb": str(opt_glb_path), "preset": "Original"},
                resource_snapshot=res_snap,
            )
            opt_ok = opt_res.get("state") == "completed" and opt_glb_path.is_file() and opt_glb_path.stat().st_size > 0
            executed_validators["BuildQueueManager.run_structured_operation(gltfpack_optimize)"] = {
                "executed": True,
                "ok": opt_ok,
                "state": opt_res.get("state"),
                "reason": opt_res.get("reason"),
                "output_glb": str(opt_glb_path.resolve()) if opt_glb_path.is_file() else None,
                "output_sha256": hashlib.sha256(opt_glb_path.read_bytes()).hexdigest() if opt_glb_path.is_file() else None,
            }
            if not opt_ok:
                failures.append(f"gltfpack_optimize failed: {opt_res.get('reason') or opt_res.get('state')}")
            else:
                eq = verify_glb_equivalence(src_path, opt_glb_path)
                eq_ok = bool(eq.get("passed"))
                executed_validators["verify_glb_equivalence"] = {
                    "executed": True,
                    "ok": eq_ok,
                    "max_drift": eq.get("max_drift"),
                    "attrs_ok": eq.get("attrs_ok"),
                    "mats_ok": eq.get("mats_ok"),
                    "bounds_ok": eq.get("bounds_ok"),
                }
                if not eq_ok:
                    failures.append(f"verify_glb_equivalence failed: attrs_ok={eq.get('attrs_ok')}, mats_ok={eq.get('mats_ok')}, bounds_ok={eq.get('bounds_ok')}")
        else:
            executed_validators["BuildQueueManager.run_structured_operation(gltfpack_optimize)"] = {
                "executed": False,
                "ok": False,
                "reason": "gltfpack.exe not present on host",
            }
            failures.append("gltfpack.exe not present on host")

        # Execute bw_conversion_fidelity.validate_report on a real schema-compliant report
        kind_map = {"map": "maps", "character": "characters", "weapon": "weapons"}
        subj_kind = kind_map.get(asset_type, "props")
        cats = {
            cat: ({"applicable": True, "evidence_state": "offline_only"} if cat == subj_kind else {"applicable": False})
            for cat in _cf.CATEGORIES
        }
        fidelity_doc = {
            "schema": "bw_conversion_fidelity/1",
            "run_id": job_id,
            "stage": "preflight",
            "provenance": "verified",
            "subject": {"id": asset_name, "kind": subj_kind},
            "converter": {
                "name": mf["target_converter"],
                "version": "offline_preflight",
                "source_hash": tool_hashes.get("blackwing_studio_hub.py", ""),
            },
            "evidence": {"state": "offline_only", "source_sha256": mf["source_sha256"]},
            "categories": cats,
            "preflight": {"checks": []},
            "source_inventory": {"files": [mf["source_glb"]]},
            "output_inventory": {"files": [str(opt_glb_path.resolve())] if opt_glb_path.is_file() else []},
            "loss_ledger": [],
            "material_substitutions": [],
            "skeletons": [],
            "package": {"complete": False, "compiled_bo7_package": False},
        }
        fid_res = _cf.validate_report(fidelity_doc)
        fid_errors = fid_res.get("errors") or []
        executed_validators["bw_conversion_fidelity.validate_report"] = {
            "executed": True,
            "ok": bool(fid_res.get("ok")),
            "error_count": len(fid_errors),
            "classification": fid_res.get("classification"),
        }
        if not fid_res.get("ok"):
            failures.append(f"bw_conversion_fidelity.validate_report failed: {len(fid_errors)} errors")

        artifacts = {
            "conversion_recipe": {"path": str(recipe_path.resolve()), "sha256": hashlib.sha256(recipe_path.read_bytes()).hexdigest()},
            "animation_preservation_manifest": {"path": str(anim_path.resolve()), "sha256": hashlib.sha256(anim_path.read_bytes()).hexdigest()},
            "universal_collision_validation": {"path": str(collision_path.resolve()), "sha256": hashlib.sha256(collision_path.read_bytes()).hexdigest()},
        }
        for name, info in artifacts.items():
            if not Path(info["path"]).is_file() or len(info["sha256"]) != 64:
                failures.append(f"artifact verification failed: {name}")

        overall_ok = len(failures) == 0
        proof = {
            "schema": "bw_offline_conversion_proof/1",
            "job_id": job_id,
            "asset_name": asset_name,
            "asset_type": asset_type,
            "source_glb": mf["source_glb"],
            "source_sha256": mf["source_sha256"],
            "material_inventory_sha256": mf["material_inventory_sha256"],
            "resource_measurement": res_snap,
            "artifacts": artifacts,
            "executed_validators": executed_validators,
            "executed_functions": sorted(executed_validators.keys()),
            "failures": failures,
            "blockers": mf["blockers"],
            "compiled_bo7_package": False,
            "execution_authorized": False,
            "ready_for_authorized_linker": False,
        }
        proof_path = out_dir / "offline_conversion_proof.json"
        _atomic_json(proof_path, proof)
        return {
            "ok": overall_ok,
            "stage": "OFFLINE_CONVERSION_PROOF_STAGED" if overall_ok else "OFFLINE_CONVERSION_PROOF_FAILED",
            "failures": failures,
            "compiled_bo7_package": False,
            "execution_authorized": False,
            "ready_for_authorized_linker": False,
            "proof_path": str(proof_path),
            "proof": proof,
        }

    def validate_audio_fixture(self, source_path: Path) -> Dict[str, Any]:
        """Classify and content-address-deduplicate a weapon/map audio folder or ZIP fixture.

        Preserves original hashed identifiers and all event/attachment associations.
        Never claims complete weapon conversion when models/textures/skeletons/animations are absent.
        """
        import zipfile

        src = Path(source_path)
        if not src.exists():
            return {"ok": False, "error": f"Audio fixture not found: {src}"}

        audio_exts = {".ogg", ".wav", ".flac", ".mp3"}
        entries: List[Dict[str, Any]] = []
        archive_sha256: Optional[str] = None

        if src.is_file() and src.suffix.lower() == ".zip":
            archive_sha256 = hashlib.sha256(src.read_bytes()).hexdigest()
            with zipfile.ZipFile(src, "r") as zf:
                for info in sorted(zf.infolist(), key=lambda i: i.filename):
                    if info.is_dir():
                        continue
                    ext = Path(info.filename).suffix.lower()
                    if ext not in audio_exts:
                        continue
                    data = zf.read(info.filename)
                    entries.append({
                        "original_path": info.filename,
                        "original_id": Path(info.filename).stem,
                        "ext": ext,
                        "bytes": len(data),
                        "sha256": hashlib.sha256(data).hexdigest(),
                    })
        elif src.is_dir():
            for f in sorted(p for p in src.rglob("*") if p.is_file() and p.suffix.lower() in audio_exts):
                rel = str(f.relative_to(src)).replace("\\", "/")
                data = f.read_bytes()
                entries.append({
                    "original_path": rel,
                    "original_id": f.stem,
                    "ext": f.suffix.lower(),
                    "bytes": len(data),
                    "sha256": hashlib.sha256(data).hexdigest(),
                })
        else:
            return {"ok": False, "error": f"Unsupported audio fixture path: {src}"}

        def _classify_event(rel_path: str) -> Dict[str, str]:
            low = rel_path.lower()
            event = "other"
            if any(k in low for k in ("fire", "shot", "shoot", "burst")):
                event = "firing"
            elif any(k in low for k in ("mag_in", "magin", "insert")):
                event = "mag_insert"
            elif any(k in low for k in ("mag_out", "magout", "remove")):
                event = "mag_remove"
            elif any(k in low for k in ("charge", "bolt", "cock", "pull")):
                event = "charge"
            elif any(k in low for k in ("raise", "equip", "draw", "first")):
                event = "raise"
            elif "reload" in low:
                event = "reload"
            reload_type = "empty" if "empty" in low else ("tactical" if "tac" in low or "reload" in low else "none")
            mag_cfg = "fast" if "fast" in low else ("extended" if "ext" in low else "stock")
            return {"event": event, "reload_type": reload_type, "mag_config": mag_cfg}

        groups: Dict[str, Dict[str, Any]] = {}
        for item in entries:
            item["classification"] = _classify_event(item["original_path"])
            sha = item["sha256"]
            if sha not in groups:
                groups[sha] = {
                    "content_sha256": sha,
                    "bytes": item["bytes"],
                    "ext": item["ext"],
                    "canonical_id": item["original_id"],
                    "aliases": [],
                }
            groups[sha]["aliases"].append({
                "original_path": item["original_path"],
                "original_id": item["original_id"],
                "classification": item["classification"],
            })

        total = len(entries)
        if total == 0:
            return {
                "ok": False,
                "error": "Empty audio fixture: no supported audio files found",
                "source_path": str(src.resolve()),
                "archive_sha256": archive_sha256,
                "audio_only_fixture": True,
                "complete_weapon_conversion_ready": False,
                "execution_authorized": False,
            }
        import bw_audio_fidelity as _af
        unique = len(groups)
        return {
            "ok": True,
            "schema": "bw_audio_fixture_validation/1",
            "source_path": str(src.resolve()),
            "archive_sha256": archive_sha256,
            "total_audio_files": total,
            "unique_content_groups": unique,
            "duplicate_entries": total - unique,
            "content_addressed_groups": list(groups.values()),
            "audio_fidelity_schema": _af.SCHEMA,
            "classification_provenance": "filename_inferred_not_verified_source_metadata",
            "audio_only_fixture": True,
            "complete_weapon_conversion_ready": False,
            "missing_weapon_components": ["models", "textures", "skeletons", "animations"],
            "execution_authorized": False,
        }

class KronosCustomCamoPackBuilder:
    """Offline staging and validation for Kronos 1.36 custom camo PNG slot packs.

    Layout: <staging_root>/kronos/Assets/Camos/<pack_name>/<camo_name>/<slot>.png
    Valid slots: 0..35. A slot must be a structurally valid PNG (signature,
    chunk order/CRC, IHDR, bounded IDAT decompression to exactly the expected
    scanlines, IEND, no trailing bytes), not merely PNG magic bytes.
    Install into live cod25 remains strictly owner-gated (never performed here);
    known live-game path markers are refused, but that heuristic is not an
    authorization boundary -- callers must keep staging_root isolated.
    Existing packs are never overwritten unless overwrite=True, and then the
    whole previous camo directory is retained as a sibling backup that
    rollback_pack() can restore byte-for-byte.
    """

    PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
    MAX_PNG_BYTES = 64 * 1024 * 1024
    MAX_PNG_DIMENSION = 8192
    MAX_PNG_PIXELS = 8192 * 8192
    KNOWN_CAMO_TARGETS = {
        "infestation": "sat_camo_comp_04_zm",
    }
    _SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-]{0,63}$")
    _WINDOWS_RESERVED = frozenset(
        ["con", "prn", "aux", "nul"]
        + [f"{p}{n}" for p in ("com", "lpt") for n in range(10)]
    )
    _LIVE_PATH_MARKERS = frozenset(
        ["cod25", "blackops7", "black ops 7", "call of duty black ops 7"]
    )
    _SLOT_FILE_RE = re.compile(r"^(0|[1-9][0-9]?)\.png$")

    def __init__(self, staging_root: Path):
        self.staging_root = Path(staging_root)

    @classmethod
    def _validate_safe_name(cls, value: str, field: str) -> str:
        # ASCII-only by design: this rejects separators, ../, absolute/drive/
        # UNC forms, dots, trailing dots/spaces and every non-ASCII (hence
        # every Unicode-normalization) spelling. No silent stripping.
        if not isinstance(value, str) or not cls._SAFE_NAME_RE.match(value):
            raise ValueError(f"invalid {field}: {value!r}")
        if value.casefold() in cls._WINDOWS_RESERVED:
            raise ValueError(f"invalid {field} (Windows reserved name): {value!r}")
        return value

    @classmethod
    def resolve_camo_target(cls, camo_name: str) -> str:
        if not isinstance(camo_name, str):
            raise ValueError(f"invalid camo_name: {camo_name!r}")
        folded = camo_name.casefold()
        for alias, target in cls.KNOWN_CAMO_TARGETS.items():
            if folded in (alias.casefold(), target.casefold()):
                return cls._validate_safe_name(target, "camo_name")
        return cls._validate_safe_name(camo_name, "camo_name")

    @classmethod
    def validate_png(cls, data: bytes) -> Dict[str, Any]:
        """Structural PNG validation; raises ValueError on anything doubtful.

        Pixels are never retained or interpreted beyond the exact decompressed
        scanline length and filter bytes, and decompression is capped at that
        expected length + 1, so a decompression bomb cannot expand in memory.
        """
        if len(data) > cls.MAX_PNG_BYTES:
            raise ValueError(f"PNG exceeds {cls.MAX_PNG_BYTES} bytes")
        if not data.startswith(cls.PNG_MAGIC):
            raise ValueError("not a PNG (bad signature)")
        pos = len(cls.PNG_MAGIC)
        ihdr = None
        plte_entries = None
        idat = bytearray()
        seen_idat = False
        idat_ended = False
        seen_iend = False
        first = True
        while pos < len(data):
            if pos + 8 > len(data):
                raise ValueError("truncated PNG chunk header")
            length = struct.unpack_from(">I", data, pos)[0]
            ctype = data[pos + 4:pos + 8]
            if length > 0x7FFFFFFF or not all(
                    65 <= b <= 90 or 97 <= b <= 122 for b in ctype):
                raise ValueError("invalid PNG chunk length/type")
            end = pos + 8 + length
            if end + 4 > len(data):
                raise ValueError("truncated PNG chunk")
            payload = data[pos + 8:end]
            crc = struct.unpack_from(">I", data, end)[0]
            if zlib.crc32(ctype + payload) & 0xFFFFFFFF != crc:
                raise ValueError(f"PNG CRC mismatch in {ctype!r}")
            pos = end + 4
            name = ctype.decode("ascii")
            if first and name != "IHDR":
                raise ValueError("first PNG chunk is not IHDR")
            first = False
            if name != "IDAT" and seen_idat:
                idat_ended = True
            if name == "IHDR":
                if ihdr is not None or length != 13:
                    raise ValueError("duplicate/malformed IHDR")
                ihdr = struct.unpack(">IIBBBBB", payload)
            elif name == "PLTE":
                if plte_entries is not None or seen_idat or length % 3 \
                        or not 3 <= length <= 768:
                    raise ValueError("duplicate/misplaced/malformed PLTE")
                plte_entries = length // 3
            elif name == "IDAT":
                if idat_ended:
                    raise ValueError("non-contiguous IDAT chunks")
                seen_idat = True
                idat.extend(payload)
            elif name == "IEND":
                if length != 0 or pos != len(data):
                    raise ValueError("malformed IEND or trailing bytes after IEND")
                seen_iend = True
            elif name[0].isupper():
                raise ValueError(f"unknown critical PNG chunk {name!r}")
        if ihdr is None or not seen_idat or not seen_iend:
            raise ValueError("PNG missing IHDR, IDAT or IEND")
        width, height, depth, colour, compression, filtering, interlace = ihdr
        depths = {0: (1, 2, 4, 8, 16), 2: (8, 16), 3: (1, 2, 4, 8),
                  4: (8, 16), 6: (8, 16)}
        if not (1 <= width <= cls.MAX_PNG_DIMENSION
                and 1 <= height <= cls.MAX_PNG_DIMENSION
                and width * height <= cls.MAX_PNG_PIXELS):
            raise ValueError(f"PNG dimensions out of range: {width}x{height}")
        if colour not in depths or depth not in depths[colour] \
                or compression != 0 or filtering != 0 or interlace not in (0, 1):
            raise ValueError("unsupported/invalid PNG IHDR fields")
        if colour == 3 and (plte_entries is None or plte_entries > 2 ** depth):
            raise ValueError("indexed PNG missing/oversized PLTE")
        if colour in (0, 4) and plte_entries is not None:
            raise ValueError("PLTE not allowed for this PNG colour type")
        channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[colour]
        bits_per_pixel = channels * depth
        passes = [(0, 0, 1, 1)] if interlace == 0 else [
            (0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4),
            (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2)]
        rows = []  # (row_bytes,) per scanline, in stream order
        for x0, y0, dx, dy in passes:
            pw = (width - x0 + dx - 1) // dx if width > x0 else 0
            ph = (height - y0 + dy - 1) // dy if height > y0 else 0
            if pw and ph:
                rows.extend([1 + (pw * bits_per_pixel + 7) // 8] * ph)
        expected = sum(rows)
        stream = zlib.decompressobj()
        try:
            raw = stream.decompress(bytes(idat), expected + 1)
        except zlib.error as exc:
            raise ValueError(f"corrupt PNG IDAT stream: {exc}") from exc
        if len(raw) != expected or stream.unconsumed_tail \
                or not stream.eof or stream.unused_data:
            raise ValueError("PNG IDAT does not decode to exactly the "
                             "expected scanlines (truncated, extra or bomb)")
        offset = 0
        for row_bytes in rows:
            if raw[offset] > 4:
                raise ValueError("invalid PNG scanline filter type")
            offset += row_bytes
        return {"width": width, "height": height, "bit_depth": depth,
                "colour_type": colour, "interlace": interlace}

    def _staging_root_checked(self) -> Path:
        if self.staging_root.is_symlink():
            raise ValueError("staging_root must not be a symlink")
        self.staging_root.mkdir(parents=True, exist_ok=True)
        root = self.staging_root.resolve()
        if any(part.casefold() in self._LIVE_PATH_MARKERS for part in root.parts):
            raise ValueError("staging_root looks like a live game directory; "
                             "camo staging never installs into the game")
        return root

    @staticmethod
    def _ensure_dir(root: Path, target: Path) -> Path:
        """Create target under root component by component, refusing symlinks."""
        current = root
        for part in target.relative_to(root).parts:
            current = current / part
            if current.is_symlink():
                raise ValueError(f"symlink in staging path refused: {current}")
            if current.exists() and not current.is_dir():
                raise ValueError(f"staging path component is not a directory: {current}")
            current.mkdir(exist_ok=True)
        if current.resolve() != target:
            raise ValueError("staging path escapes staging_root")
        return current

    @staticmethod
    def _refuse_case_sibling(parent: Path, name: str) -> None:
        if parent.is_dir():
            for child in parent.iterdir():
                if child.name != name and child.name.casefold() == name.casefold():
                    raise ValueError(
                        f"case-insensitive name collision: {name!r} vs {child.name!r}")

    @staticmethod
    def _refuse_symlinks_recursive(path: Path) -> None:
        if path.is_symlink():
            raise ValueError(f"symlink refused: {path}")
        for dirpath, dirnames, filenames in os.walk(path):
            for entry in dirnames + filenames:
                if (Path(dirpath) / entry).is_symlink():
                    raise ValueError(f"symlink refused: {Path(dirpath) / entry}")

    @staticmethod
    def _unique_sibling(parent: Path, prefix: str) -> Path:
        for _ in range(100):
            candidate = parent / f"{prefix}{time.time_ns()}-{os.getpid()}"
            if not candidate.exists() and not candidate.is_symlink():
                return candidate
        raise ValueError("could not allocate a unique staging directory")

    def stage_pack(self, pack_name: str, camo_name: str,
                   slot_sources: Dict[int, Path],
                   overwrite: bool = False) -> Dict[str, Any]:
        """Stage a Kronos 1.36 custom camo pack into an isolated offline directory."""
        pack = self._validate_safe_name(pack_name, "pack_name")
        camo = self.resolve_camo_target(camo_name)
        if not isinstance(slot_sources, dict) or not slot_sources:
            raise ValueError("slot_sources must contain at least one slot (0..35)")

        validated: List[tuple] = []
        for slot, src_path in slot_sources.items():
            # Exact ints only: bool, 1.9, "1" and "+1" must not silently
            # coerce onto (and duplicate/overwrite) a real slot.
            if type(slot) is not int or not 0 <= slot <= 35:
                raise ValueError(f"camo slot out of range (0..35): {slot!r}")
            src = Path(src_path)
            if src.is_symlink() or not src.is_file():
                raise FileNotFoundError(
                    f"missing or symlinked camo PNG for slot {slot}: {src}")
            if src.stat().st_size > self.MAX_PNG_BYTES:
                raise ValueError(f"slot {slot} PNG exceeds {self.MAX_PNG_BYTES} bytes")
            data = src.read_bytes()
            try:
                png = self.validate_png(data)
            except ValueError as exc:
                raise ValueError(f"slot {slot} source is not a valid PNG "
                                 f"({exc}): {src}") from exc
            validated.append((slot, src, data, png))
        validated.sort(key=lambda row: row[0])

        root = self._staging_root_checked()
        camos_root = root / "kronos" / "Assets" / "Camos"
        self._ensure_dir(root, camos_root)
        self._refuse_case_sibling(camos_root, pack)
        pack_parent = self._ensure_dir(root, camos_root / pack)
        self._refuse_case_sibling(pack_parent, camo)
        pack_dir = pack_parent / camo
        if pack_dir.is_symlink():
            raise ValueError(f"symlink in staging path refused: {pack_dir}")
        if pack_dir.exists():
            if not overwrite:
                raise ValueError("camo pack already staged; pass overwrite=True "
                                 f"to replace it (a backup is kept): {pack_dir}")
            self._refuse_symlinks_recursive(pack_dir)
        backup_dir = (self._unique_sibling(pack_parent, f".{camo}.backup-")
                      if pack_dir.exists() else None)

        staged_files = [{
            "slot": slot,
            "source": str(src.resolve()),
            "staged_path": str(pack_dir / f"{slot}.png"),
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "png": png,
        } for slot, src, data, png in validated]
        manifest = {
            "schema": "bw_kronos_custom_camo_pack/1",
            "kronos_format": "1.36_png_slot_pack",
            "pack_name": pack,
            "camo_name": camo,
            "staged_dir": str(pack_dir),
            "installed_to_live_game": False,
            "owner_approval_required_for_install": True,
            "backup_path": str(backup_dir) if backup_dir else None,
            "slots": staged_files,
        }
        # Build the complete replacement beside the target, then swap whole
        # directories: no torn pack, no stale slots from a previous staging,
        # and a failed swap restores the backup byte-for-byte.
        tmp_dir = self._unique_sibling(pack_parent, f".{camo}.tmp-")
        tmp_dir.mkdir()
        try:
            for slot, _src, data, _png in validated:
                (tmp_dir / f"{slot}.png").write_bytes(data)
            _atomic_json(tmp_dir / "pack_manifest.json", manifest)
            if backup_dir is not None:
                os.replace(pack_dir, backup_dir)
            try:
                os.replace(tmp_dir, pack_dir)
            except BaseException:
                if backup_dir is not None and backup_dir.exists() \
                        and not pack_dir.exists():
                    os.replace(backup_dir, pack_dir)
                raise
        finally:
            if tmp_dir.is_dir() and not tmp_dir.is_symlink():
                shutil.rmtree(tmp_dir, ignore_errors=True)
        return {"ok": True, "manifest_path": str(pack_dir / "pack_manifest.json"),
                "manifest": manifest,
                "backup_path": str(backup_dir) if backup_dir else None}

    def rollback_pack(self, pack_name: str, camo_name: str,
                      backup_dir: Path) -> Dict[str, Any]:
        """Restore a backup kept by stage_pack(overwrite=True), byte-for-byte.

        The displaced current pack is retained as a sibling, never deleted.
        """
        pack = self._validate_safe_name(pack_name, "pack_name")
        camo = self.resolve_camo_target(camo_name)
        root = self._staging_root_checked()
        pack_parent = root / "kronos" / "Assets" / "Camos" / pack
        backup = Path(backup_dir)
        if backup.parent.resolve() != pack_parent.resolve() \
                or not backup.name.startswith(f".{camo}.backup-") \
                or not backup.is_dir():
            raise ValueError(f"not a backup of this camo pack: {backup}")
        self._refuse_symlinks_recursive(backup)
        pack_dir = pack_parent / camo
        if pack_dir.is_symlink():
            raise ValueError(f"symlink in staging path refused: {pack_dir}")
        displaced = None
        if pack_dir.exists():
            self._refuse_symlinks_recursive(pack_dir)
            displaced = self._unique_sibling(pack_parent, f".{camo}.displaced-")
            os.replace(pack_dir, displaced)
        try:
            os.replace(backup, pack_dir)
        except BaseException:
            if displaced is not None and displaced.exists() and not pack_dir.exists():
                os.replace(displaced, pack_dir)
            raise
        return {"ok": True, "staged_dir": str(pack_dir),
                "displaced_path": str(displaced) if displaced else None,
                "installed_to_live_game": False}

    def detect_pack_collisions(self, pack_load_order: List[str]) -> Dict[str, Any]:
        """Detect camo/slot overrides across staged packs.

        Keys are case-insensitive (Windows/Kronos paths are). The reported
        winner is only the caller-supplied load order's last pack; Kronos's
        real precedence is not verified by this offline code.
        """
        if not isinstance(pack_load_order, (list, tuple)):
            raise ValueError("pack_load_order must be a list of pack names")
        names = [self._validate_safe_name(p, "pack_name") for p in pack_load_order]
        if len({n.casefold() for n in names}) != len(names):
            raise ValueError("duplicate (case-insensitive) pack in load order")
        root = self._staging_root_checked()
        camos_root = root / "kronos" / "Assets" / "Camos"
        owners: Dict[str, List[str]] = {}
        for pack_name in names:
            pdir = camos_root / pack_name
            if pdir.is_symlink() or not pdir.is_dir():
                raise FileNotFoundError(f"staged pack not found: {pdir}")
            seen_camos = set()
            for camo_dir in sorted(pdir.iterdir()):
                if camo_dir.name.startswith("."):
                    continue  # backups / displaced / temp, never live slots
                if camo_dir.is_symlink() or not camo_dir.is_dir():
                    raise ValueError(f"unexpected entry in staged pack: {camo_dir}")
                self._validate_safe_name(camo_dir.name, "camo_name")
                if camo_dir.name.casefold() in seen_camos:
                    raise ValueError("case-insensitive camo collision in "
                                     f"{pack_name}: {camo_dir.name!r}")
                seen_camos.add(camo_dir.name.casefold())
                for entry in sorted(camo_dir.iterdir()):
                    if entry.name == "pack_manifest.json" and entry.is_file() \
                            and not entry.is_symlink():
                        continue
                    match = self._SLOT_FILE_RE.match(entry.name)
                    if entry.is_symlink() or not entry.is_file() or not match \
                            or int(match.group(1)) > 35:
                        raise ValueError(f"unexpected file in staged camo: {entry}")
                    key = f"{camo_dir.name.casefold()}/{int(match.group(1))}.png"
                    owners.setdefault(key, []).append(pack_name)
        collisions = [
            {"target": key, "packs": packs, "effective_winner": packs[-1],
             "winner_basis": "caller_supplied_load_order_last_wins_"
                             "unverified_against_kronos"}
            for key, packs in sorted(owners.items())
            if len(packs) > 1
        ]
        return {
            "ok": True,
            "pack_load_order": names,
            "collision_count": len(collisions),
            "collisions": collisions,
        }

class BlackwingStudioHub:
    """Unified facade wired into blackwing_assistant_server.py."""


class BlackwingStudioHub:
    """Unified facade wired into blackwing_assistant_server.py."""

    def __init__(self, state_dir: Path, lock_path: Optional[Path] = None):
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.builds = BuildQueueManager(self.state_dir, lock_path=lock_path)
        self.readiness = ReadinessRegistry(self.state_dir / "readiness.json")
        self.performance = PerformanceCenter(self.state_dir / "performance_history.json")
        self.recovery = ConversionRecoveryEngine(self.state_dir / "recovery_history.json")
        self.dependencies = DependencyRegistry(self.state_dir / "dependencies.json")
        self.vault = BaselineVault(self.state_dir / "baseline_vault")
        self.camo_packs = KronosCustomCamoPackBuilder(self.state_dir / "kronos_camo_packs")

    def open_project(self, root: Path):
        """Unified project platform (templates, snapshots, dependency graph, evidence readiness)."""
        import studio_project_core
        return studio_project_core.open_project(Path(root))

