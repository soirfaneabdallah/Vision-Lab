"""Versioned model storage and activation metadata for Vision Lab.

A model release is installed under:
    models_root/versions/pipeline/version/
and contains a visionlab_model.json manifest.

The manifest is explicit: runtime component filenames are never guessed.
This module does not download or execute models.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

PIPELINES = frozenset({"fish", "waste"})
COMPONENTS = {
    "fish": frozenset({"dinov2", "fish", "fish_labels", "anomaly"}),
    "waste": frozenset({"waste_direct"}),
}
_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$")
_COMPONENT_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")


class ModelVersionError(ValueError):
    """Invalid, missing or unsafe model version metadata."""


class ModelVersionStore:
    """Lists installed versions and stores one active version per pipeline."""

    MANIFEST_NAME = "visionlab_model.json"
    SELECTION_NAME = "active_model_versions.json"

    def __init__(self, models_root: str | Path):
        self.models_root = Path(models_root).expanduser().resolve()
        self.versions_root = self.models_root / "versions"
        self.selection_path = self.models_root / self.SELECTION_NAME
        self.versions_root.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _safe_version(value: Any) -> str:
        version = str(value or "").strip()
        if not _VERSION_RE.fullmatch(version) or version in {".", ".."}:
            raise ModelVersionError(f"Version de modèle invalide : {value!r}")
        return version

    @staticmethod
    def _safe_pipeline(value: Any) -> str:
        pipeline = str(value or "").strip().lower()
        if pipeline not in PIPELINES:
            raise ModelVersionError(f"Pipeline inconnu : {value!r}")
        return pipeline

    def version_dir(self, pipeline: str, version: str) -> Path:
        pipeline = self._safe_pipeline(pipeline)
        version = self._safe_version(version)
        result = (self.versions_root / pipeline / version).resolve()
        try:
            result.relative_to(self.versions_root)
        except ValueError as exc:
            raise ModelVersionError("Chemin de version hors du dossier autorisé.") from exc
        return result

    def read_manifest(self, pipeline: str, version: str) -> dict[str, Any]:
        directory = self.version_dir(pipeline, version)
        path = directory / self.MANIFEST_NAME
        if not path.is_file():
            raise ModelVersionError(f"Manifeste absent : {path}")
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ModelVersionError(f"Manifeste illisible : {exc}") from exc
        if not isinstance(payload, dict):
            raise ModelVersionError("Le manifeste doit être un objet JSON.")
        if payload.get("schema_version") != "1.0":
            raise ModelVersionError("Version de schéma du manifeste non prise en charge.")
        if payload.get("pipeline") != pipeline or payload.get("version") != version:
            raise ModelVersionError("Le pipeline ou la version du manifeste ne correspond pas au dossier.")
        components = payload.get("components")
        if not isinstance(components, dict) or not components:
            raise ModelVersionError("Le manifeste ne déclare aucun composant.")
        normalized: dict[str, str] = {}
        for key, filename in components.items():
            if not isinstance(key, str) or not _COMPONENT_RE.fullmatch(key) or key not in COMPONENTS[pipeline]:
                raise ModelVersionError(f"Composant non autorisé pour {pipeline} : {key!r}")
            if not isinstance(filename, str) or not filename.strip():
                raise ModelVersionError(f"Fichier invalide pour le composant {key}.")
            candidate = Path(filename)
            if candidate.is_absolute() or candidate.name != filename or filename in {".", ".."} or "\x00" in filename:
                raise ModelVersionError(f"Nom de fichier dangereux : {filename!r}")
            normalized[key] = filename
        required = {"dinov2", "fish", "fish_labels"} if pipeline == "fish" else {"waste_direct"}
        missing_required = required.difference(normalized)
        if missing_required:
            raise ModelVersionError(
                "Manifeste incomplet pour le pipeline "
                + pipeline
                + " : "
                + ", ".join(sorted(missing_required))
            )
        declared_files = payload.get("files", list(normalized.values()))
        if not isinstance(declared_files, list) or not declared_files:
            raise ModelVersionError("La liste des fichiers du manifeste est invalide.")
        safe_files = []
        for filename in declared_files:
            candidate = Path(filename) if isinstance(filename, str) else None
            if (
                candidate is None
                or candidate.is_absolute()
                or candidate.name != filename
                or filename in {"", ".", ".."}
                or "/" in filename
                or "\\" in filename
                or "\x00" in filename
            ):
                raise ModelVersionError(f"Nom de fichier dangereux : {filename!r}")
            if filename not in safe_files:
                safe_files.append(filename)
        if not set(normalized.values()).issubset(safe_files):
            raise ModelVersionError("La liste files ne couvre pas tous les composants.")
        payload["components"] = normalized
        payload["files"] = safe_files
        return payload

    def list_installed(self, pipeline: str | None = None) -> list[dict[str, Any]]:
        pipelines = [self._safe_pipeline(pipeline)] if pipeline else sorted(PIPELINES)
        results = []
        for name in pipelines:
            root = self.versions_root / name
            if not root.is_dir():
                continue
            for directory in sorted(root.iterdir(), key=lambda item: item.name, reverse=True):
                if not directory.is_dir():
                    continue
                try:
                    manifest = self.read_manifest(name, directory.name)
                    components = manifest["components"]
                    declared_files = manifest.get("files", list(components.values()))
                    missing = [filename for filename in declared_files if not (directory / filename).is_file()]
                    results.append({
                        "pipeline": name,
                        "version": directory.name,
                        "name": str(manifest.get("name") or directory.name),
                        "description": str(manifest.get("description") or ""),
                        "components": components,
                        "requirements": manifest.get("requirements", {}),
                        "installed": not missing,
                        "missing_files": missing,
                        "directory": str(directory),
                    })
                except ModelVersionError as exc:
                    results.append({
                        "pipeline": name,
                        "version": directory.name,
                        "name": directory.name,
                        "installed": False,
                        "error": str(exc),
                        "missing_files": [],
                        "components": {},
                        "directory": str(directory),
                    })
        return results

    def get_selection(self) -> dict[str, str]:
        if not self.selection_path.is_file():
            return {}
        try:
            payload = json.loads(self.selection_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            return {}
        if not isinstance(payload, dict):
            return {}
        selected = {}
        for pipeline, version in payload.items():
            try:
                selected[self._safe_pipeline(pipeline)] = self._safe_version(version)
            except ModelVersionError:
                continue
        return selected

    def set_active(self, pipeline: str, version: str) -> dict[str, str]:
        pipeline = self._safe_pipeline(pipeline)
        version = self._safe_version(version)
        manifest = self.read_manifest(pipeline, version)
        directory = self.version_dir(pipeline, version)
        declared_files = manifest.get("files", list(manifest["components"].values()))
        missing = [name for name in declared_files if not (directory / name).is_file()]
        if missing:
            raise ModelVersionError("Activation refusée : fichiers manquants : " + ", ".join(missing))
        selection = self.get_selection()
        selection[pipeline] = version
        self.selection_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.selection_path.with_suffix(".tmp")
        temporary.write_text(json.dumps(selection, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        temporary.replace(self.selection_path)
        return selection

    def restore_selection(self, selection: dict[str, str]) -> dict[str, str]:
        """Restore a previously captured selection after a failed runtime load."""
        normalized = {}
        for pipeline, version in (selection or {}).items():
            pipeline = self._safe_pipeline(pipeline)
            version = self._safe_version(version)
            self.read_manifest(pipeline, version)
            normalized[pipeline] = version
        self.selection_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.selection_path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(normalized, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        temporary.replace(self.selection_path)
        return normalized

    def get_component_path(self, pipeline: str, component: str) -> Path | None:
        pipeline = self._safe_pipeline(pipeline)
        version = self.get_selection().get(pipeline)
        if not version:
            return None
        manifest = self.read_manifest(pipeline, version)
        filename = manifest["components"].get(component)
        if not filename:
            return None
        path = self.version_dir(pipeline, version) / filename
        return path if path.is_file() else None


def assess_hardware_compatibility(requirements: dict[str, Any] | None, hardware: dict[str, Any] | None) -> dict[str, Any]:
    """Return warnings without blocking the user's decision."""
    requirements = requirements if isinstance(requirements, dict) else {}
    hardware = hardware if isinstance(hardware, dict) else {}
    memory = hardware.get("memory", {}) if isinstance(hardware.get("memory"), dict) else {}
    disk = hardware.get("disk", {}) if isinstance(hardware.get("disk"), dict) else {}
    gpu = hardware.get("gpu", {}) if isinstance(hardware.get("gpu"), dict) else {}
    warnings, unknown, checks = [], [], []

    def compare(label: str, required: Any, available: Any, unit: str) -> None:
        if required is None:
            return
        try:
            need, have = float(required), float(available)
        except (TypeError, ValueError):
            unknown.append(label)
            return
        ok = have >= need
        checks.append({"resource": label, "required": need, "available": have, "unit": unit, "ok": ok})
        if not ok:
            warnings.append(f"{label} insuffisant : {have:g} {unit} disponibles, {need:g} {unit} requis.")

    compare("RAM", requirements.get("ram_gb"), memory.get("available_gb"), "Go")
    compare("Espace disque", requirements.get("disk_gb"), disk.get("free_gb"), "Go")
    devices = gpu.get("devices", [])
    vram_values = []
    if isinstance(devices, list):
        for item in devices:
            if not isinstance(item, dict):
                continue
            try:
                vram_values.append(float(item.get("total_vram_gb", 0) or 0))
            except (TypeError, ValueError):
                continue
    available_vram = max(vram_values) if vram_values else None
    compare("VRAM", requirements.get("vram_gb"), available_vram, "Go")
    if requirements.get("gpu") is True:
        if not devices:
            warnings.append(
                "Le modèle demande un GPU, mais aucun GPU compatible n'a été détecté."
            )
        else:
            # La présence d'une carte NVIDIA ne suffit pas : l'application
            # exécute les modèles ONNX et doit disposer d'un fournisseur ONNX
            # CUDA/TensorRT réellement utilisable.
            runtime = hardware.get("onnx_runtime")
            if not isinstance(runtime, dict):
                unknown.append("Fournisseur GPU ONNX")
            else:
                cuda_available = runtime.get("cuda_provider_available")
                tensorrt_available = runtime.get("tensorrt_provider_available")
                if cuda_available is True or tensorrt_available is True:
                    checks.append({
                        "resource": "Fournisseur GPU ONNX",
                        "available": "CUDA" if cuda_available is True else "TensorRT",
                        "ok": True,
                    })
                elif cuda_available is False and tensorrt_available is False:
                    warnings.append(
                        "Un GPU est détecté, mais ONNX Runtime ne fournit aucun "
                        "accélérateur CUDA/TensorRT. Le modèle ne pourra pas utiliser "
                        "le GPU dans cette installation."
                    )
                else:
                    unknown.append("Fournisseur GPU ONNX")
    return {"compatible": not warnings, "warnings": warnings, "unknown": unknown, "checks": checks, "can_override": True}
