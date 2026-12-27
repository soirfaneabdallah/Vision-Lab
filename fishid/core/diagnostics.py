
# fishid/core/diagnostics.py

from __future__ import annotations

import importlib.util
import platform
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


DEPENDENCIES = {
    "PySide6": "PySide6",
    "OpenCV": "cv2",
    "NumPy": "numpy",
    "Pandas": "pandas",
    "PyTorch": "torch",
    "TorchVision": "torchvision",
    "ONNX Runtime": "onnxruntime",
    "Ultralytics": "ultralytics",
    "Pillow": "PIL",
    "Matplotlib": "matplotlib",
    "psutil": "psutil",
    "ONNX": "onnx",
}


def _is_installed(module_name: str) -> bool:
    try:
        return importlib.util.find_spec(module_name) is not None
    except (ImportError, ValueError, ModuleNotFoundError):
        return False


def collect_software_diagnostics() -> dict[str, Any]:
    """
    Collecte les informations logicielles.

    Aucun accès au GPU, à CUDA, à la mémoire système ou aux capteurs
    matériels n'est effectué dans cette fonction.
    """

    dependencies = {}

    for display_name, module_name in DEPENDENCIES.items():
        dependencies[display_name] = {
            "installed": _is_installed(module_name),
            "module": module_name,
        }

    return {
        "timestamp": datetime.now().astimezone().isoformat(),
        "python": sys.version,
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "system": platform.system(),
        "machine": platform.machine(),
        "architecture": platform.architecture()[0],
        "dependencies": dependencies,
        "hardware_diagnostics_performed": False,
    }


def _parse_nvidia_smi_output(output: str) -> list[dict[str, Any]]:
    """Parse la sortie CSV de nvidia-smi sans supposer que tous les champs existent."""
    devices = []
    for line in str(output or "").splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) < 6:
            continue
        try:
            index = int(parts[0])
            total_mb = float(parts[2])
            used_mb = float(parts[3])
            free_mb = float(parts[4])
        except (TypeError, ValueError):
            continue
        device = {
            "index": index,
            "name": parts[1],
            "total_vram_gb": round(total_mb / 1024, 2),
            "used_vram_gb": round(used_mb / 1024, 2),
            "free_vram_gb": round(free_mb / 1024, 2),
            "detection_source": "nvidia-smi",
        }
        try:
            device["utilization_percent"] = float(parts[5].replace("%", "").strip())
        except (TypeError, ValueError):
            pass
        devices.append(device)
    return devices


def collect_hardware_diagnostics(
    consent: bool = False,
) -> dict[str, Any]:
    """
    Collecte les informations matérielles uniquement après consentement.

    consent doit être explicitement True.

    Les interrogations matérielles sont limitées aux informations
    nécessaires au diagnostic de compatibilité.
    """

    if consent is not True:
        return {
            "authorized": False,
            "message": (
                "Diagnostic matériel non effectué : "
                "autorisation explicite nécessaire."
            ),
        }

    result = {
        "authorized": True,
        "timestamp": datetime.now().astimezone().isoformat(),
        "cpu": {},
        "memory": {},
        "gpu": {},
        "onnx_runtime": {},
        "warnings": [],
    }

    # CPU et RAM : psutil est importé uniquement après consentement.
    try:
        import psutil

        result["cpu"] = {
            "logical_cores": psutil.cpu_count(logical=True),
            "physical_cores": psutil.cpu_count(logical=False),
            "usage_percent": psutil.cpu_percent(interval=0.5),
        }

        memory = psutil.virtual_memory()

        result["memory"] = {
            "total_gb": round(memory.total / (1024 ** 3), 2),
            "available_gb": round(memory.available / (1024 ** 3), 2),
            "used_percent": memory.percent,
        }

    except Exception as exc:
        result["warnings"].append(
            f"Informations CPU/RAM indisponibles : {exc}"
        )

    # GPU PyTorch : import et interrogation uniquement après consentement.
    try:
        import torch

        gpu = {
            "pytorch_installed": True,
            "pytorch_version": str(torch.__version__),
            "cuda_available": False,
            "devices": [],
        }

        if torch.cuda.is_available():
            gpu["cuda_available"] = True
            gpu["cuda_version"] = torch.version.cuda

            for index in range(torch.cuda.device_count()):
                properties = torch.cuda.get_device_properties(index)

                device = {
                    "index": index,
                    "name": properties.name,
                    "total_vram_gb": round(properties.total_memory / (1024 ** 3), 2),
                    "compute_capability": f"{properties.major}.{properties.minor}",
                }
                try:
                    free_bytes, total_bytes = torch.cuda.mem_get_info(index)
                    device.update({
                        "used_vram_gb": round((total_bytes - free_bytes) / (1024 ** 3), 2),
                        "free_vram_gb": round(free_bytes / (1024 ** 3), 2),
                    })
                except Exception:
                    pass
                gpu["devices"].append(device)

        result["gpu"] = gpu

    except ImportError:
        result["gpu"] = {
            "pytorch_installed": False,
            "cuda_available": False,
            "devices": [],
        }

    except Exception as exc:
        result["warnings"].append(
            f"Diagnostic GPU PyTorch impossible : {exc}"
        )

    # nvidia-smi complète les informations de VRAM et d'utilisation GPU,
    # même lorsque PyTorch détecte déjà le périphérique.
    try:
        result.setdefault("gpu", {})
        current_gpu = result["gpu"]
        completed = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=index,name,memory.total,memory.used,memory.free,utilization.gpu",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True, text=True, timeout=4, check=False,
        )
        if completed.returncode == 0:
            detected = _parse_nvidia_smi_output(completed.stdout)
            existing = {int(device.get("index", -1)): device
                        for device in current_gpu.get("devices", [])}
            for device in detected:
                existing.setdefault(device["index"], {}).update(device)
            current_gpu["devices"] = [existing[key] for key in sorted(existing)]
            if detected:
                current_gpu["detection_source"] = "nvidia-smi"
        current_gpu.setdefault("device_detected", bool(current_gpu.get("devices")))
    except (OSError, subprocess.SubprocessError):
        result.setdefault("gpu", {}).setdefault(
            "device_detected",
            bool(result.get("gpu", {}).get("devices")),
        )

    # Espace disque du volume qui héberge le dossier utilisateur.
    try:
        disk_path = Path.home().anchor or str(Path.home())
        disk_usage = shutil.disk_usage(disk_path)
        result["disk"] = {
            "path": disk_path,
            "total_gb": round(disk_usage.total / (1024 ** 3), 2),
            "used_gb": round(disk_usage.used / (1024 ** 3), 2),
            "free_gb": round(disk_usage.free / (1024 ** 3), 2),
        }
    except Exception as exc:
        result["disk"] = {}
        result["warnings"].append(f"Informations disque indisponibles : {exc}")

    # ONNX Runtime : inventaire des fournisseurs disponibles.
    try:
        import onnxruntime as ort

        providers = ort.get_available_providers()

        result["onnx_runtime"] = {
            "version": ort.__version__,
            "available_providers": providers,
            "cuda_provider_available": (
                "CUDAExecutionProvider" in providers
            ),
            "tensorrt_provider_available": (
                "TensorrtExecutionProvider" in providers
            ),
        }

    except ImportError:
        result["onnx_runtime"] = {
            "installed": False,
            "available_providers": [],
        }

    except Exception as exc:
        result["warnings"].append(
            f"Diagnostic ONNX Runtime impossible : {exc}"
        )

    return result


def collect_diagnostics(
    include_hardware: bool = False,
    consent: bool = False,
) -> dict[str, Any]:
    """
    API générale compatible avec les anciens appels.

    Par défaut, seules les informations logicielles sont collectées.

    Pour le diagnostic matériel, les deux paramètres doivent être
    explicitement activés :
        collect_diagnostics(include_hardware=True, consent=True)
    """

    software = collect_software_diagnostics()

    if include_hardware and consent:
        software["hardware"] = collect_hardware_diagnostics(
            consent=True
        )
        software["hardware_diagnostics_performed"] = True

    elif include_hardware:
        software["hardware"] = collect_hardware_diagnostics(
            consent=False
        )

    return software


def format_diagnostics(data: dict[str, Any]) -> str:
    """Produit un rapport textuel lisible."""

    lines = [
        "VISION LAB — RAPPORT DE DIAGNOSTIC",
        "=" * 48,
        "",
        f"Date : {data.get('timestamp', 'Inconnue')}",
        f"Python : {data.get('python_version', 'Inconnu')}",
        f"Système : {data.get('system', 'Inconnu')}",
        f"Plateforme : {data.get('platform', 'Inconnue')}",
        f"Architecture : {data.get('architecture', 'Inconnue')}",
        "",
        "DÉPENDANCES LOGICIELLES",
        "-" * 48,
    ]

    for name, info in data.get("dependencies", {}).items():
        installed = info.get("installed", False)
        status = "Installé" if installed else "Absent"
        lines.append(f"{name:<20} : {status}")

    hardware = data.get("hardware")

    lines.extend([
        "",
        "DIAGNOSTIC MATÉRIEL",
        "-" * 48,
    ])

    if not hardware:
        lines.append("Diagnostic matériel non demandé.")

    elif not hardware.get("authorized", False):
        lines.append("Diagnostic matériel non autorisé.")

    else:
        cpu = hardware.get("cpu", {})
        memory = hardware.get("memory", {})
        gpu = hardware.get("gpu", {})
        ort = hardware.get("onnx_runtime", {})

        if cpu:
            lines.append(
                f"Cœurs logiques : {cpu.get('logical_cores', 'Inconnu')}"
            )
            lines.append(
                f"Cœurs physiques : {cpu.get('physical_cores', 'Inconnu')}"
            )
            lines.append(
                f"Utilisation CPU : {cpu.get('usage_percent', 'Inconnue')} %"
            )

        if memory:
            lines.append(
                f"RAM totale : {memory.get('total_gb', 'Inconnue')} Go"
            )
            lines.append(
                f"RAM disponible : {memory.get('available_gb', 'Inconnue')} Go"
            )

        lines.append(
            f"PyTorch : {gpu.get('pytorch_version', 'Non disponible')}"
        )

        lines.append(
            f"CUDA disponible : {gpu.get('cuda_available', False)}"
        )

        for device in gpu.get("devices", []):
            lines.append(
                f"GPU {device['index']} : {device['name']}"
            )
            lines.append(
                f"VRAM : {device.get('used_vram_gb', 'Inconnue')} Go utilisée / "
                f"{device['total_vram_gb']} Go totale"
            )
            if device.get("utilization_percent") is not None:
                lines.append(f"Utilisation GPU : {device['utilization_percent']:.0f} %")

        disk = hardware.get("disk", {})
        if disk:
            lines.append(
                f"Espace disque libre : {disk.get('free_gb', 'Inconnu')} Go "
                f"sur {disk.get('path', 'volume système')}"
            )

        if ort:
            lines.append(
                f"ONNX Runtime : {ort.get('version', 'Inconnu')}"
            )
            lines.append(
                "Fournisseurs : "
                + ", ".join(ort.get("available_providers", []))
            )

        for warning in hardware.get("warnings", []):
            lines.append(f"AVERTISSEMENT : {warning}")

    lines.extend([
        "",
        "=" * 48,
        "Fin du rapport.",
    ])

    return "\n".join(lines)
