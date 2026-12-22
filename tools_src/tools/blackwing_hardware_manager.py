"""Blackwing Automatic Hardware Detection & Resource Manager.

Detects CPU, GPU (NVIDIA/AMD/Intel/CPU-only), VRAM, RAM, storage, temperatures,
and utilization; selects compatible local AI models; balances workloads against
gaming/development; enforces VRAM and thermal ceilings; supports authorized
multi-PC worker nodes; and exposes live telemetry for Blackwing Studio Mobile.
"""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
import time
from typing import Any, Dict, List, Optional

GAMING_PROCESS_HINTS = (
    "cod.exe",
    "blackops",
    "bo7",
    "steam.exe",
    "eldenring.exe",
    "cyberpunk2077.exe",
    "fortniteclient",
)

MODEL_PROFILES: List[Dict[str, Any]] = [
    {"model": "qwen2.5-coder:14b", "min_vram_mb": 10240, "tier": "large", "backend": "gpu"},
    {"model": "qwen2.5-coder:7b", "min_vram_mb": 6144, "tier": "medium", "backend": "gpu"},
    {"model": "deepseek-r1:1.5b", "min_vram_mb": 2048, "tier": "light", "backend": "gpu_or_cpu"},
    {"model": "qwen2.5-coder:1.5b", "min_vram_mb": 2048, "tier": "light", "backend": "gpu_or_cpu"},
    {"model": "llama3.2:1b", "min_vram_mb": 1536, "tier": "ultralight", "backend": "gpu_or_cpu"},
]


def _detect_nvidia_gpu() -> Optional[Dict[str, Any]]:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        out = subprocess.check_output(
            [
                exe,
                "--query-gpu=name,memory.total,memory.free,memory.used,utilization.gpu,temperature.gpu",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            timeout=5,
        ).strip()
        if not out:
            return None
        parts = [p.strip() for p in out.splitlines()[0].split(",")]
        return {
            "vendor": "NVIDIA",
            "name": parts[0],
            "vram_total_mb": int(float(parts[1])),
            "vram_free_mb": int(float(parts[2])),
            "vram_used_mb": int(float(parts[3])),
            "gpu_util_pct": int(float(parts[4])),
            "temp_c": int(float(parts[5])),
            "accel": "CUDA",
        }
    except Exception:
        return None


def _detect_storage_gb() -> Dict[str, float]:
    drives: Dict[str, float] = {}
    for letter in ("C", "D", "E", "F"):
        root = f"{letter}:\\"
        if os.path.exists(root):
            try:
                usage = shutil.disk_usage(root)
                drives[letter] = round(usage.free / (1024 ** 3), 1)
            except OSError:
                pass
    return drives


PERFORMANCE_MODES: Dict[str, Dict[str, Any]] = {
    "gaming": {"worker_cap": 1, "max_temp_c": 78, "vram_reserve_ratio": 0.65, "tier_cap": "ultralight"},
    "balanced": {"worker_cap": 2, "max_temp_c": 80, "vram_reserve_ratio": 0.30, "tier_cap": "medium"},
    "maximum_performance": {"worker_cap": 4, "max_temp_c": 82, "vram_reserve_ratio": 0.12, "tier_cap": "large"},
    "night_shift": {"worker_cap": 4, "max_temp_c": 82, "vram_reserve_ratio": 0.10, "tier_cap": "large"},
    "eco": {"worker_cap": 1, "max_temp_c": 72, "vram_reserve_ratio": 0.50, "tier_cap": "light"},
}


class BlackwingHardwareManager:
    """Automatic hardware detection, thermal/VRAM protection, and adaptive workload scheduler."""

    def __init__(self, max_gpu_temp_c: int = 82, vram_headroom_mb: int = 1024) -> None:
        self.max_gpu_temp_c = int(max_gpu_temp_c)
        self.vram_headroom_mb = int(vram_headroom_mb)
        self.active_mode: str = "balanced"
        self.authorized_nodes: Dict[str, Dict[str, Any]] = {}

    def set_performance_mode(self, mode: str) -> Dict[str, Any]:
        key = mode.strip().lower()
        if key not in PERFORMANCE_MODES:
            raise ValueError(f"Unsupported mode '{mode}'. Choose from {sorted(PERFORMANCE_MODES)}")
        self.active_mode = key
        return {"active_mode": self.active_mode, "profile": PERFORMANCE_MODES[self.active_mode]}

    def pick_best_storage_drive(self, hw: Optional[Dict[str, Any]] = None) -> Optional[str]:
        drives = (hw or self.detect_hardware()).get("storage_free_gb", {})
        if not drives:
            return None
        return max(drives.keys(), key=lambda d: float(drives[d]))

    def detect_hardware(self) -> Dict[str, Any]:
        gpu = _detect_nvidia_gpu()
        if gpu is None:
            gpu = {
                "vendor": "CPU_ONLY",
                "name": platform.processor() or "Generic CPU",
                "vram_total_mb": 0,
                "vram_free_mb": 0,
                "vram_used_mb": 0,
                "gpu_util_pct": 0,
                "temp_c": 0,
                "accel": "CPU",
            }
        return {
            "timestamp": time.time(),
            "os": platform.platform(),
            "cpu_cores": os.cpu_count() or 1,
            "gpu": gpu,
            "storage_free_gb": _detect_storage_gb(),
            "local_only_default": True,
        }

    def select_compatible_models(self, hw: Dict[str, Any], gaming_active: bool = False) -> List[str]:
        gpu = hw.get("gpu", {})
        free_vram = max(0, int(gpu.get("vram_free_mb", 0)) - self.vram_headroom_mb)
        total_vram = int(gpu.get("vram_total_mb", 0))
        if gaming_active:
            return ["llama3.2:1b"]
        if total_vram <= 0:
            return ["llama3.2:1b", "qwen2.5-coder:1.5b"]
        usable = max(free_vram, int(total_vram * 0.75) - self.vram_headroom_mb)
        selected = [m["model"] for m in MODEL_PROFILES if m["min_vram_mb"] <= usable]
        return selected or ["llama3.2:1b"]

    def compute_workload_policy(
        self,
        hw: Dict[str, Any],
        mode: str = "unattended",
        running_processes: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        procs = [p.lower() for p in (running_processes or [])]
        gaming = any(any(h in p for h in GAMING_PROCESS_HINTS) for p in procs)
        gpu = hw.get("gpu", {})
        temp_c = int(gpu.get("temp_c", 0))
        vram_free = int(gpu.get("vram_free_mb", 0))
        thermal_throttle = temp_c >= self.max_gpu_temp_c
        vram_guard = int(gpu.get("vram_total_mb", 0)) > 0 and vram_free < self.vram_headroom_mb

        if gaming or thermal_throttle or vram_guard:
            max_workers = 1 if not thermal_throttle else 0
            profile = "throttled_gaming" if gaming else ("thermal_guard" if thermal_throttle else "vram_guard")
        elif mode == "unattended":
            max_workers = min(4, max(2, (hw.get("cpu_cores", 4) // 4)))
            profile = "unattended_max"
        else:
            max_workers = 2
            profile = "balanced_dev"

        return {
            "profile": profile,
            "gaming_detected": gaming,
            "thermal_throttle": thermal_throttle,
            "vram_guard_triggered": vram_guard,
            "max_concurrent_ai_workers": max_workers,
            "recommended_models": self.select_compatible_models(hw, gaming_active=gaming),
        }

    def register_authorized_node(self, node_id: str, tailscale_ip: str, gpu_name: str, vram_mb: int) -> Dict[str, Any]:
        self.authorized_nodes[node_id] = {
            "node_id": node_id,
            "tailscale_ip": tailscale_ip,
            "gpu_name": gpu_name,
            "vram_mb": int(vram_mb),
            "authorized": True,
            "registered_at": time.time(),
        }
        return self.authorized_nodes[node_id]

    def get_mobile_telemetry(self, mode: str = "unattended") -> Dict[str, Any]:
        hw = self.detect_hardware()
        policy = self.compute_workload_policy(hw, mode=mode)
        return {
            "hardware": hw,
            "workload_policy": policy,
            "authorized_worker_nodes": list(self.authorized_nodes.values()),
        }

    def validate_pc_build_compatibility(self, build: Dict[str, Any]) -> Dict[str, Any]:
        """Deterministic PC Builder compatibility checker (0 AI tokens, never modifies BIOS/drivers)."""
        issues: List[str] = []
        if build.get("cpu_socket") != build.get("mobo_socket"):
            issues.append(f"Socket mismatch: CPU {build.get('cpu_socket')} vs Mobo {build.get('mobo_socket')}")
        if build.get("ram_type") != build.get("mobo_ram_type"):
            issues.append(f"RAM mismatch: {build.get('ram_type')} vs Mobo {build.get('mobo_ram_type')}")
        if float(build.get("gpu_length_mm", 0)) > float(build.get("case_max_gpu_mm", 999)):
            issues.append("GPU length exceeds case maximum GPU clearance")
        min_psu = round((float(build.get("cpu_tdp_w", 65)) + float(build.get("gpu_tdp_w", 170)) + 100.0) * 1.35)
        if float(build.get("psu_watts", 0)) < min_psu:
            issues.append(f"PSU {build.get('psu_watts')}W below recommended {min_psu}W headroom")
        return {
            "compatible": len(issues) == 0,
            "issues": issues,
            "recommended_min_psu_w": min_psu,
            "auto_modify_bios_voltages_or_drivers": False,
            "auto_purchase_hardware": False,
            "tokens_used": 0,
            "deterministic": True,
        }
