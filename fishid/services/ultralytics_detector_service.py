"""Téléchargement, export et préparation de détecteurs Ultralytics.

Les poids sont résolus depuis les assets officiels GitHub, leur SHA-256 et
leur taille sont vérifiés, puis ils sont exportés en ONNX et testés avec
le détecteur réellement utilisé par Vision Lab avant toute installation.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
import uuid

from pathlib import Path
from typing import Any, Callable

from fishid.core.model_downloader import (
    DownloadCancelled,
    ModelDownloader,
)
from fishid.core.model_sources.base_source import ResolvedArtifact

LOGGER = logging.getLogger(__name__)

RELEASE_API_URL = "https://api.github.com/repos/ultralytics/assets/releases/latest"
ASSETS_REPOSITORY = "ultralytics/assets"
MAX_DOWNLOAD_BYTES = 1024 * 1024 * 1024
EXPORT_IMAGE_SIZE = 640
EXPORT_OPSET = 17
EXPORT_CONFIDENCE = 0.01
EXPORT_IOU = 0.45
EXPORT_MAX_DETECTIONS = 300

_DETECTION_CHECKPOINT_PATTERNS = (
    re.compile(r"yolo(?:26|11|12)(?:n|s|m|l|x)\.pt", re.IGNORECASE),
    re.compile(r"yolov8(?:n|s|m|l|x)\.pt", re.IGNORECASE),
    re.compile(r"yolov10(?:n|s|m|b|l|x)\.pt", re.IGNORECASE),
    re.compile(r"yolov9(?:t|s|m|c|e)\.pt", re.IGNORECASE),
    re.compile(r"yolov5(?:nu|su|mu|lu|xu)\.pt", re.IGNORECASE),
)


class UltralyticsDetectorError(RuntimeError):
    """Erreur lors de la préparation d'un détecteur Ultralytics."""


class UltralyticsDetectorService:
    """Installe localement des poids de détection Ultralytics vérifiés."""

    def __init__(
        self,
        models_dir: str | Path,
        downloader_factory: Callable[..., Any] | None = None,
        yolo_factory: Callable[..., Any] | None = None,
        runtime_detector_factory: Callable[..., Any] | None = None,
        urlopen_func: Callable[..., Any] | None = None,
    ) -> None:
        self.models_dir = Path(models_dir).expanduser().resolve()
        self.store_dir = self.models_dir / "ultralytics"
        self.store_dir.mkdir(parents=True, exist_ok=True)

        self.downloader_factory = downloader_factory or ModelDownloader
        self.yolo_factory = yolo_factory
        self.runtime_detector_factory = runtime_detector_factory
        self.urlopen_func = urlopen_func or urllib.request.urlopen

    @staticmethod
    def is_supported_detection_checkpoint(checkpoint: str) -> bool:
        """N'accepte que les checkpoints .pt de détection connus du catalogue."""
        if not isinstance(checkpoint, str) or Path(checkpoint).name != checkpoint:
            return False
        return any(pattern.fullmatch(checkpoint) for pattern in _DETECTION_CHECKPOINT_PATTERNS)

    @classmethod
    def asset_from_release(
        cls,
        release: dict[str, Any],
        checkpoint: str,
    ) -> dict[str, Any]:
        """Valide une entrée d'asset avant de créer une ressource téléchargeable."""
        if not cls.is_supported_detection_checkpoint(checkpoint):
            raise UltralyticsDetectorError(
                f"Checkpoint de détection non pris en charge : {checkpoint!r}."
            )

        if not isinstance(release, dict):
            raise UltralyticsDetectorError("Réponse de Release GitHub invalide.")

        tag = release.get("tag_name")
        assets = release.get("assets")
        if not isinstance(tag, str) or not tag.strip() or not isinstance(assets, list):
            raise UltralyticsDetectorError("La Release officielle est incomplète.")

        matches = [
            item for item in assets
            if isinstance(item, dict) and item.get("name") == checkpoint
        ]
        if not matches:
            raise UltralyticsDetectorError(
                f"{checkpoint} n'est pas présent dans la dernière Release "
                "officielle Ultralytics. Aucun fichier de remplacement n'est deviné."
            )

        asset = matches[0]
        url = asset.get("browser_download_url")
        size = asset.get("size")
        digest = asset.get("digest")

        parsed = urllib.parse.urlparse(url or "")
        expected_prefix = f"/{ASSETS_REPOSITORY}/releases/download/"
        if (
            parsed.scheme != "https"
            or parsed.netloc.lower() != "github.com"
            or not parsed.path.startswith(expected_prefix)
            or parsed.query
            or parsed.fragment
        ):
            raise UltralyticsDetectorError(
                f"URL officielle invalide pour {checkpoint}."
            )

        if not isinstance(size, int) or size <= 0 or size > MAX_DOWNLOAD_BYTES:
            raise UltralyticsDetectorError(
                f"Taille officielle absente ou hors limite pour {checkpoint}."
            )

        if (
            not isinstance(digest, str)
            or not digest.startswith("sha256:")
            or not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest)
        ):
            raise UltralyticsDetectorError(
                f"GitHub ne fournit pas d'empreinte SHA-256 exploitable "
                f"pour {checkpoint}. Téléchargement refusé."
            )

        return {
            "filename": checkpoint,
            "url": url,
            "size_bytes": size,
            "sha256": digest.split(":", 1)[1].lower(),
            "release_tag": tag,
            "release_url": release.get("html_url"),
            "published_at": release.get("published_at"),
        }

    def _fetch_latest_release(self) -> dict[str, Any]:
        request = urllib.request.Request(
            RELEASE_API_URL,
            headers={
                "User-Agent": "VisionLab-ModelCenter/3.0",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            method="GET",
        )
        try:
            with self.urlopen_func(request, timeout=30) as response:
                status = getattr(response, "status", 200)
                if status != 200:
                    raise UltralyticsDetectorError(
                        f"GitHub a répondu HTTP {status} pour la Release Ultralytics."
                    )
                payload = response.read(8 * 1024 * 1024 + 1)
        except urllib.error.HTTPError as exc:
            raise UltralyticsDetectorError(
                f"Lecture de la Release Ultralytics impossible : HTTP {exc.code}."
            ) from exc
        except urllib.error.URLError as exc:
            raise UltralyticsDetectorError(
                f"Connexion à GitHub impossible : {exc.reason}."
            ) from exc

        if len(payload) > 8 * 1024 * 1024:
            raise UltralyticsDetectorError(
                "La réponse GitHub dépasse la taille maximale attendue."
            )
        try:
            release = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise UltralyticsDetectorError(
                "GitHub a renvoyé une Release illisible."
            ) from exc
        if not isinstance(release, dict):
            raise UltralyticsDetectorError("Structure de Release GitHub invalide.")
        return release

    @staticmethod
    def _sha256_file(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    @staticmethod
    def _normalise_names(raw_names: Any) -> list[str]:
        if isinstance(raw_names, dict):
            try:
                ordered = sorted(raw_names.items(), key=lambda item: int(item[0]))
            except (TypeError, ValueError):
                ordered = sorted(raw_names.items(), key=lambda item: str(item[0]))
            names = [str(value).strip() for _key, value in ordered]
        elif isinstance(raw_names, (tuple, list)):
            names = [str(value).strip() for value in raw_names]
        else:
            names = []

        names = [name for name in names if name]
        if not names:
            raise UltralyticsDetectorError(
                "Le checkpoint ne fournit aucun nom de classe exploitable."
            )
        return names

    def _create_yolo_model(self, checkpoint_path: Path):
        if self.yolo_factory is not None:
            return self.yolo_factory(str(checkpoint_path))

        # Empêche l'export de modifier l'environnement Python en installant
        # silencieusement des dépendances. Les dépendances absentes provoquent
        # une erreur explicite et doivent être ajoutées au packaging.
        try:
            from ultralytics import YOLO
            from ultralytics.utils import SETTINGS

            try:
                self._ultralytics_settings = SETTINGS
                self._previous_auto_install = SETTINGS.get("auto_install")
                SETTINGS["auto_install"] = False
            except Exception:
                self._ultralytics_settings = None
                self._previous_auto_install = None
                LOGGER.debug("La configuration auto_install Ultralytics est indisponible.")
            return YOLO(str(checkpoint_path))
        except ImportError as exc:
            raise UltralyticsDetectorError(
                "Le paquet Ultralytics n'est pas installé dans cet environnement."
            ) from exc

    def _create_runtime_detector(self, onnx_path: Path):
        if self.runtime_detector_factory is not None:
            return self.runtime_detector_factory(str(onnx_path))

        from fishid.core.object_detector_yolov8 import YOLOv8Detector
        return YOLOv8Detector(model_path=str(onnx_path))

    def _validate_with_vision_lab_runtime(self, onnx_path: Path) -> tuple[list[int], int]:
        """Charge le graph avec le détecteur de production et lance une inférence."""
        detector = self._create_runtime_detector(onnx_path)
        runtime_errors: list[str] = []
        error_signal = getattr(detector, "error_occurred", None)
        if error_signal is not None and callable(getattr(error_signal, "connect", None)):
            error_signal.connect(runtime_errors.append)

        try:
            loaded = detector.load_model(use_gpu=False)
            if loaded is not True:
                raise UltralyticsDetectorError(
                    "ONNX Runtime n'a pas réussi à charger le détecteur exporté."
                )

            session = getattr(detector, "session", None)
            if session is None:
                raise UltralyticsDetectorError(
                    "Le détecteur ne possède aucune session ONNX Runtime."
                )

            outputs = session.get_outputs()
            if not outputs:
                raise UltralyticsDetectorError(
                    "Le modèle ONNX ne fournit aucune sortie."
                )

            shape = getattr(outputs[0], "shape", None)
            if (
                not isinstance(shape, (list, tuple))
                or len(shape) != 3
                or shape[-1] != 6
            ):
                raise UltralyticsDetectorError(
                    "Format ONNX incompatible avec le décodeur Vision Lab : "
                    f"sortie observée {shape!r}, format attendu [batch, détections, 6]."
                )

            import numpy as np

            probe = np.zeros(
                (EXPORT_IMAGE_SIZE, EXPORT_IMAGE_SIZE, 3),
                dtype=np.uint8,
            )
            detector.detect_objects(probe)

            if runtime_errors:
                raise UltralyticsDetectorError(
                    "L'inférence de contrôle a échoué dans Vision Lab : "
                    + runtime_errors[-1]
                )

            detection_count = int(shape[1]) if isinstance(shape[1], int) else 0
            return [int(value) if isinstance(value, int) else -1 for value in shape], detection_count

        finally:
            unload = getattr(detector, "unload_model", None)
            if callable(unload):
                unload()

    @staticmethod
    def _emit_progress(
        callback: Callable[[dict[str, Any]], None] | None,
        stage: str,
        message: str,
        percent: int | None = None,
        **details: Any,
    ) -> None:
        if callback is None:
            return
        payload: dict[str, Any] = {
            "stage": stage,
            "message": message,
            "percent": percent,
        }
        payload.update(details)
        try:
            callback(payload)
        except Exception:
            LOGGER.exception("Le callback de progression du Model Center a échoué.")

    def prepare_detector(
        self,
        checkpoint: str,
        cancel_event: threading.Event | None = None,
        progress_callback: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        """Télécharge, exporte, teste et installe un détecteur ONNX.

        Le modèle final n'est publié dans le registre utilisateur qu'après
        vérification du SHA-256, export ONNX et test d'inférence réel.
        """
        if not self.is_supported_detection_checkpoint(checkpoint):
            raise UltralyticsDetectorError(
                f"Checkpoint non pris en charge : {checkpoint!r}."
            )
        if cancel_event is not None and cancel_event.is_set():
            raise DownloadCancelled("Préparation annulée avant le démarrage.")

        release = self._fetch_latest_release()
        asset = self.asset_from_release(release, checkpoint)
        artifact = ResolvedArtifact(
            filename=checkpoint,
            location=asset["url"],
            provider="direct_url",
            sha256=asset["sha256"],
            is_remote=True,
        )

        stem = Path(checkpoint).stem
        final_dir = self.store_dir / stem
        temporary_root = Path(tempfile.mkdtemp(
            prefix=f".{stem}-stage-",
            dir=self.store_dir,
        ))
        backup_dir: Path | None = None
        stage_model_dir = temporary_root / stem
        stage_model_dir.mkdir(parents=True, exist_ok=True)

        try:
            self._emit_progress(
                progress_callback,
                "resolve",
                f"Release {asset['release_tag']} identifiée. Vérification de l'asset terminée.",
                0,
                checkpoint=checkpoint,
                total=asset["size_bytes"],
            )

            if cancel_event is not None and cancel_event.is_set():
                raise DownloadCancelled("Préparation annulée avant le téléchargement.")

            download_dir = temporary_root / "download"
            download_dir.mkdir(parents=True, exist_ok=True)
            downloader = self.downloader_factory(
                download_dir,
                max_download_bytes=MAX_DOWNLOAD_BYTES,
            )

            def on_download_progress(received: int, total: int | None) -> None:
                percent = (
                    int(min(100, received * 100 / total))
                    if isinstance(total, int) and total > 0
                    else None
                )
                self._emit_progress(
                    progress_callback,
                    "download",
                    f"Téléchargement de {checkpoint}…",
                    percent,
                    received=int(received),
                    total=total,
                )

            downloaded_path = downloader.download(
                artifact=artifact,
                cancel_event=cancel_event,
                progress_callback=on_download_progress,
                expected_size=asset["size_bytes"],
                overwrite=True,
            )
            downloaded_path = Path(downloaded_path).resolve()
            try:
                downloaded_path.relative_to(download_dir.resolve())
            except ValueError as exc:
                raise UltralyticsDetectorError(
                    "Le téléchargeur a renvoyé un fichier hors du dossier temporaire."
                ) from exc

            if not downloaded_path.is_file():
                raise UltralyticsDetectorError(
                    "Le fichier de poids n'a pas été créé après le téléchargement."
                )

            self._emit_progress(
                progress_callback,
                "export",
                "Poids reçus et SHA-256 vérifié. Chargement et export ONNX sur CPU…",
                None,
            )

            previous_autoinstall = os.environ.get("YOLO_AUTOINSTALL")
            os.environ["YOLO_AUTOINSTALL"] = "False"
            try:
                yolo_model = self._create_yolo_model(downloaded_path)
                task = str(getattr(yolo_model, "task", "")).strip().lower()
                if task != "detect":
                    raise UltralyticsDetectorError(
                        f"Cette opération accepte uniquement la tâche detection, pas {task!r}."
                    )

                names = self._normalise_names(getattr(yolo_model, "names", None))
                export_result = yolo_model.export(
                    format="onnx",
                    imgsz=EXPORT_IMAGE_SIZE,
                    dynamic=False,
                    simplify=False,
                    opset=EXPORT_OPSET,
                    nms=True,
                    conf=EXPORT_CONFIDENCE,
                    iou=EXPORT_IOU,
                    max_det=EXPORT_MAX_DETECTIONS,
                    device="cpu",
                )
            finally:
                if previous_autoinstall is None:
                    os.environ.pop("YOLO_AUTOINSTALL", None)
                else:
                    os.environ["YOLO_AUTOINSTALL"] = previous_autoinstall

                settings = getattr(self, "_ultralytics_settings", None)
                previous_setting = getattr(self, "_previous_auto_install", None)
                if settings is not None and previous_setting is not None:
                    settings["auto_install"] = previous_setting

            if cancel_event is not None and cancel_event.is_set():
                raise DownloadCancelled(
                    "Préparation annulée après export ; les fichiers temporaires seront supprimés."
                )

            if not export_result:
                raise UltralyticsDetectorError(
                    "Ultralytics n'a pas retourné le chemin du fichier ONNX exporté."
                )
            exported_onnx = Path(str(export_result)).expanduser().resolve()
            if not exported_onnx.is_file() or exported_onnx.stat().st_size <= 0:
                raise UltralyticsDetectorError(
                    "Le fichier ONNX exporté est absent ou vide."
                )

            if exported_onnx.parent != downloaded_path.parent:
                raise UltralyticsDetectorError(
                    "Le fichier ONNX a été exporté hors du dossier temporaire attendu."
                )

            staged_pt = stage_model_dir / checkpoint
            staged_onnx = stage_model_dir / f"{stem}.onnx"
            staged_names = stage_model_dir / f"{stem}.names"
            shutil.copy2(downloaded_path, staged_pt)
            shutil.copy2(exported_onnx, staged_onnx)

            external_data = Path(str(exported_onnx) + ".data")
            if external_data.is_file():
                shutil.copy2(
                    external_data,
                    Path(str(staged_onnx) + ".data"),
                )

            staged_names.write_text(
                "\n".join(names) + "\n",
                encoding="utf-8",
            )

            self._emit_progress(
                progress_callback,
                "validate",
                "Vérification du graph ONNX avec le runtime de Vision Lab…",
                None,
            )
            output_shape, max_detections = self._validate_with_vision_lab_runtime(
                staged_onnx
            )

            if cancel_event is not None and cancel_event.is_set():
                raise DownloadCancelled(
                    "Préparation annulée avant l'installation des fichiers."
                )

            manifest = {
                "schema_version": 1,
                "provider": ASSETS_REPOSITORY,
                "task": "detect",
                "detector_kind": "generic_pretrained",
                "checkpoint": checkpoint,
                "release": {
                    "tag": asset["release_tag"],
                    "url": asset.get("release_url"),
                    "published_at": asset.get("published_at"),
                    "asset_url": asset["url"],
                    "asset_sha256": asset["sha256"],
                    "asset_size_bytes": asset["size_bytes"],
                },
                "export": {
                    "format": "onnx",
                    "imgsz": EXPORT_IMAGE_SIZE,
                    "dynamic": False,
                    "opset": EXPORT_OPSET,
                    "nms": True,
                    "conf": EXPORT_CONFIDENCE,
                    "iou": EXPORT_IOU,
                    "max_det": EXPORT_MAX_DETECTIONS,
                    "device": "cpu",
                },
                "runtime_validation": {
                    "runtime": "onnxruntime",
                    "vision_lab_detector": "YOLOv8Detector",
                    "success": True,
                    "output_shape": output_shape,
                    "max_detections": max_detections,
                },
                "names": names,
                "files": {
                    checkpoint: self._sha256_file(staged_pt),
                    f"{stem}.onnx": self._sha256_file(staged_onnx),
                    f"{stem}.names": self._sha256_file(staged_names),
                },
                "license": (
                    "Ultralytics AGPL-3.0 / Enterprise terms apply; "
                    "verify the applicable license before use or distribution."
                ),
            }
            if Path(str(staged_onnx) + ".data").is_file():
                manifest["files"][f"{stem}.onnx.data"] = self._sha256_file(
                    Path(str(staged_onnx) + ".data")
                )

            (stage_model_dir / "visionlab_model.json").write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )

            if cancel_event is not None and cancel_event.is_set():
                raise DownloadCancelled("Préparation annulée avant le commit final.")

            self._emit_progress(
                progress_callback,
                "install",
                "ONNX validé. Installation atomique dans la bibliothèque locale…",
                95,
            )

            if final_dir.exists():
                backup_dir = self.store_dir / f".{stem}-backup-{uuid.uuid4().hex}"
                final_dir.replace(backup_dir)

            try:
                stage_model_dir.replace(final_dir)
            except Exception:
                if backup_dir is not None and backup_dir.exists():
                    backup_dir.replace(final_dir)
                    backup_dir = None
                raise

            if backup_dir is not None:
                shutil.rmtree(backup_dir, ignore_errors=True)
                backup_dir = None

            onnx_path = final_dir / f"{stem}.onnx"
            relative_path = onnx_path.relative_to(self.models_dir).as_posix()

            self._emit_progress(
                progress_callback,
                "complete",
                f"{checkpoint} est téléchargé, exporté et validé pour Vision Lab.",
                100,
                onnx_path=str(onnx_path),
            )

            return {
                "success": True,
                "checkpoint": checkpoint,
                "model_name": stem,
                "onnx_path": str(onnx_path),
                "relative_onnx_path": relative_path,
                "release_tag": asset["release_tag"],
                "sha256": asset["sha256"],
                "names": names,
                "output_shape": output_shape,
                "manifest_path": str(final_dir / "visionlab_model.json"),
                "message": (
                    f"{checkpoint} est prêt. Le détecteur actif n'a pas été changé."
                ),
            }

        except Exception:
            if backup_dir is not None and backup_dir.exists() and not final_dir.exists():
                try:
                    backup_dir.replace(final_dir)
                except OSError:
                    LOGGER.exception("Impossible de restaurer l'ancien détecteur sauvegardé.")
            raise

        finally:
            shutil.rmtree(temporary_root, ignore_errors=True)
            if backup_dir is not None and backup_dir.exists():
                shutil.rmtree(backup_dir, ignore_errors=True)
