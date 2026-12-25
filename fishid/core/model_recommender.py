"""Hardware-aware recommendations for official Ultralytics YOLO26 models.

The catalogue values below are transcribed from the official Ultralytics
YOLO26 detection documentation. Hardware thresholds are conservative
heuristics, not vendor guarantees or measured performance.

This module deliberately does not download or activate models. The current
Vision Lab detector adapter targets YOLOv8 ONNX; a newer model must pass an
explicit export and runtime-compatibility check before activation.
"""

from __future__ import annotations

from typing import Any


ULTRALYTICS_MODEL_URL = "https://docs.ultralytics.com/models/yolo26"

YOLO26_DETECTION_MODELS: tuple[dict[str, Any], ...] = (
    {
        "id": "yolo26n",
        "name": "YOLO26 Nano",
        "weights": "yolo26n.pt",
        "parameters_m": 2.4,
        "flops_b": 5.5,
        "map50_95": 40.9,
        "input_size": 640,
        "min_vram_gb": 2.0,
        "min_ram_gb": 8.0,
        "min_cpu_cores": 2,
        "profile": "ultra_light",
    },
    {
        "id": "yolo26s",
        "name": "YOLO26 Small",
        "weights": "yolo26s.pt",
        "parameters_m": 9.5,
        "flops_b": 20.9,
        "map50_95": 48.6,
        "input_size": 640,
        "min_vram_gb": 4.0,
        "min_ram_gb": 12.0,
        "min_cpu_cores": 4,
        "profile": "balanced",
    },
    {
        "id": "yolo26m",
        "name": "YOLO26 Medium",
        "weights": "yolo26m.pt",
        "parameters_m": 20.4,
        "flops_b": 68.4,
        "map50_95": 53.1,
        "input_size": 640,
        "min_vram_gb": 8.0,
        "min_ram_gb": 16.0,
        "min_cpu_cores": 6,
        "profile": "quality",
    },
    {
        "id": "yolo26l",
        "name": "YOLO26 Large",
        "weights": "yolo26l.pt",
        "parameters_m": 24.8,
        "flops_b": 86.8,
        "map50_95": 55.0,
        "input_size": 640,
        "min_vram_gb": 12.0,
        "min_ram_gb": 24.0,
        "min_cpu_cores": 8,
        "profile": "high_accuracy",
    },
    {
        "id": "yolo26x",
        "name": "YOLO26 XLarge",
        "weights": "yolo26x.pt",
        "parameters_m": 55.7,
        "flops_b": 194.4,
        "map50_95": 57.5,
        "input_size": 640,
        "min_vram_gb": 24.0,
        "min_ram_gb": 32.0,
        "min_cpu_cores": 12,
        "profile": "maximum_accuracy",
    },
)


def _number(mapping: Any, key: str) -> float | None:
    if not isinstance(mapping, dict):
        return None
    value = mapping.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _hardware_section(diagnostics: dict[str, Any]) -> dict[str, Any]:
    """Accept either collect_hardware_diagnostics() or collect_diagnostics()."""
    nested = diagnostics.get("hardware")
    if isinstance(nested, dict):
        return nested
    return diagnostics


def recommend_yolo_models(
    diagnostics: dict[str, Any],
) -> dict[str, Any]:
    """Rank YOLO26 detection variants against a consented hardware report.

    Missing measurements are treated conservatively. Recommendations are
    estimates and never imply compatibility with Vision Lab's active runtime.
    """
    if not isinstance(diagnostics, dict) or diagnostics.get("authorized") is False:
        return {
            "authorized": False,
            "source_url": ULTRALYTICS_MODEL_URL,
            "models": [],
            "message": "Lancez d'abord un diagnostic matériel volontaire.",
        }

    hardware = _hardware_section(diagnostics)
    cpu = hardware.get("cpu", {})
    memory = hardware.get("memory", {})
    gpu = hardware.get("gpu", {})
    ort = hardware.get("onnx_runtime", {})

    ram_gb = _number(memory, "available_gb")
    total_ram_gb = _number(memory, "total_gb")
    cores = _number(cpu, "physical_cores") or _number(cpu, "logical_cores")
    devices = gpu.get("devices", []) if isinstance(gpu, dict) else []
    best_vram = max(
        (
            float(device.get("total_vram_gb", 0))
            for device in devices
            if isinstance(device, dict)
            and isinstance(device.get("total_vram_gb"), (int, float))
        ),
        default=0.0,
    )
    gpu_available = bool(
        gpu.get("cuda_available") or gpu.get("device_detected") or devices
    ) and best_vram > 0
    providers = ort.get("available_providers", []) if isinstance(ort, dict) else []
    gpu_ort = any(
        provider in providers
        for provider in ("CUDAExecutionProvider", "TensorrtExecutionProvider")
    )

    results: list[dict[str, Any]] = []
    for model in YOLO26_DETECTION_MODELS:
        reasons: list[str] = []
        if gpu_available:
            fits = best_vram >= model["min_vram_gb"]
            if not fits:
                reasons.append(
                    f"VRAM insuffisante selon le seuil indicatif "
                    f"({model['min_vram_gb']:.0f} Go requis)."
                )
            if not gpu_ort:
                reasons.append(
                    "Fournisseur GPU ONNX Runtime non détecté ; "
                    "une exécution CPU peut rester possible après export."
                )
            status = "recommended" if fits and gpu_ort else (
                "possible" if fits else "not_recommended"
            )
        else:
            ram_ok = (
                total_ram_gb is not None
                and total_ram_gb >= model["min_ram_gb"]
            )
            cores_ok = cores is not None and cores >= model["min_cpu_cores"]
            status = "possible" if ram_ok and cores_ok else "not_recommended"
            if not ram_ok:
                reasons.append(
                    f"RAM totale inférieure au seuil indicatif "
                    f"({model['min_ram_gb']:.0f} Go)."
                )
            if not cores_ok:
                reasons.append(
                    f"Au moins {model['min_cpu_cores']} cœurs CPU sont "
                    "conseillés pour ce profil."
                )

        results.append({
            **model,
            "status": status,
            "reasons": reasons,
            "runtime_compatible": False,
            "runtime_note": (
                "Non activable directement : le détecteur actuel de Vision Lab "
                "utilise YOLOv8 ONNX. Export et tests d'intégration requis."
            ),
        })

    priority = {"recommended": 0, "possible": 1, "not_recommended": 2}
    results.sort(key=lambda item: (priority[item["status"]], item["flops_b"]))

    return {
        "authorized": True,
        "hardware_summary": {
            "total_ram_gb": total_ram_gb,
            "available_ram_gb": ram_gb,
            "physical_cores": cores,
            "gpu_available": gpu_available,
            "gpu_vram_gb": best_vram or None,
            "onnx_gpu_provider": gpu_ort,
        },
        "source_url": ULTRALYTICS_MODEL_URL,
        "models": results,
        "notice": (
            "Les seuils matériels sont des heuristiques conservatrices. "
            "Les performances réelles dépendent du format exporté, de la "
            "résolution, du batch, des pilotes et du pipeline complet."
        ),
    }
