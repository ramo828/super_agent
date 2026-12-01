"""Local hardware and installed Ollama model inventory."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from dataclasses import asdict, dataclass

import requests

from . import config


@dataclass(frozen=True)
class HardwareSnapshot:
    ram_total_gb: float | None = None
    ram_available_gb: float | None = None
    gpu_name: str | None = None
    vram_total_gb: float | None = None
    vram_free_gb: float | None = None

    def as_dict(self) -> dict:
        return asdict(self)


_SNAPSHOT_CACHE: tuple[float, HardwareSnapshot] | None = None
_MODEL_CACHE: tuple[float, dict[str, float]] | None = None


def _read_ram() -> tuple[float | None, float | None]:
    try:
        info = {}
        with open("/proc/meminfo", encoding="utf-8") as meminfo:
            for line in meminfo:
                match = re.match(r"^(MemTotal|MemAvailable):\s+(\d+)\s+kB", line)
                if match:
                    info[match.group(1)] = int(match.group(2)) / 1024 / 1024
        if "MemTotal" in info and "MemAvailable" in info:
            return round(info["MemTotal"], 2), round(info["MemAvailable"], 2)
    except OSError:
        pass
    try:
        page_size = os.sysconf("SC_PAGE_SIZE")
        total = os.sysconf("SC_PHYS_PAGES") * page_size / 1024**3
        available = os.sysconf("SC_AVPHYS_PAGES") * page_size / 1024**3
        return round(total, 2), round(available, 2)
    except (AttributeError, OSError, ValueError):
        return None, None


def _read_nvidia() -> tuple[str | None, float | None, float | None]:
    executable = shutil.which("nvidia-smi")
    if not executable:
        return None, None, None
    try:
        result = subprocess.run(
            [executable, "--query-gpu=name,memory.total,memory.free", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=3, check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None, None, None
    row = (result.stdout or "").strip().splitlines()
    if not row:
        return None, None, None
    fields = [part.strip() for part in row[0].split(",", 2)]
    if len(fields) != 3:
        return None, None, None
    try:
        return fields[0], round(float(fields[1]) / 1024, 2), round(float(fields[2]) / 1024, 2)
    except ValueError:
        return fields[0], None, None


def snapshot(refresh: bool = False) -> HardwareSnapshot:
    global _SNAPSHOT_CACHE
    if not refresh and _SNAPSHOT_CACHE and time.monotonic() - _SNAPSHOT_CACHE[0] < 15:
        return _SNAPSHOT_CACHE[1]
    ram_total, ram_available = _read_ram()
    gpu_name, vram_total, vram_free = _read_nvidia()
    override = os.getenv("SUPER_AGENT_VRAM_GB")
    if override and vram_total is None:
        try:
            vram_total = float(override)
            vram_free = vram_total
            gpu_name = "configured GPU"
        except ValueError:
            pass
    result = HardwareSnapshot(ram_total, ram_available, gpu_name, vram_total, vram_free)
    _SNAPSHOT_CACHE = time.monotonic(), result
    return result


def _model_sizes(refresh: bool = False) -> dict[str, float]:
    global _MODEL_CACHE
    if not refresh and _MODEL_CACHE and time.monotonic() - _MODEL_CACHE[0] < 60:
        return _MODEL_CACHE[1]
    url = config.OLLAMA_URL.split("/api/")[0] + "/api/tags"
    try:
        response = requests.get(url, proxies=config.NO_PROXY, timeout=3)
        response.raise_for_status()
        models = response.json().get("models", [])
    except (requests.RequestException, ValueError, TypeError):
        return {}
    sizes = {}
    for model in models:
        name, size = model.get("name") or model.get("model"), model.get("size")
        if isinstance(name, str) and isinstance(size, (int, float)):
            sizes[name] = float(size) / 1024**3
    _MODEL_CACHE = time.monotonic(), sizes
    return sizes


def model_size_gb(model: str, fallback: float | None = None) -> float | None:
    sizes = _model_sizes()
    if model in sizes:
        return sizes[model]
    latest = f"{model}:latest"
    if latest in sizes:
        return sizes[latest]
    base = model.split(":", 1)[0]
    matches = [size for name, size in sizes.items() if name.split(":", 1)[0] == base]
    if matches:
        return max(matches)
    return fallback


def model_load_estimate(size_gb: float, vram_free_gb: float | None) -> float:
    """Approximate host RAM for weights not fitting VRAM, KV cache, and runtime overhead."""
    gpu_available = max(0.0, vram_free_gb or 0.0)
    cpu_weights = max(0.0, size_gb - gpu_available)
    context_overhead = 1.4 if size_gb <= 5.5 else 1.9
    return round(cpu_weights + context_overhead + 0.8, 2)


def model_can_load(
    model: str,
    fallback_size_gb: float | None = None,
    *,
    force_large: bool = False,
    hardware: HardwareSnapshot | None = None,
) -> tuple[bool, str]:
    device = hardware or snapshot()
    size = model_size_gb(model, fallback_size_gb)
    if size is None:
        return False, "model size unknown"
    if size > 8.2 and not force_large:
        return False, f"{size:.1f} GB model exceeds automatic-load limit"
    if device.ram_available_gb is None:
        return False, "available RAM unknown"
    required = model_load_estimate(size, device.vram_free_gb)
    if device.ram_available_gb < required:
        return False, f"needs about {required:.1f} GB RAM; {device.ram_available_gb:.1f} GB available"
    return True, f"estimated RAM {required:.1f} GB / {device.ram_available_gb:.1f} GB available"
