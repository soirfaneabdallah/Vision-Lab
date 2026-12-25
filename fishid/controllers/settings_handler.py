
# fishid/controllers/settings_handler.py

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QThread, Signal, Qt
from PySide6.QtWidgets import QDialog, QMessageBox

from fishid.ui.settings_dialog import SettingsDialog
from fishid.core.model_downloader import DownloadCancelled


class _ModelInstallWorker(QObject):
    """Exécute une installation sans bloquer l'interface graphique."""

    progress = Signal(object)
    completed = Signal(object)

    def __init__(
        self,
        service,
        model_id: str,
        cancel_event: threading.Event,
    ):
        super().__init__()

        self.service = service
        self.model_id = model_id
        self.cancel_event = cancel_event

    def _on_progress(self, *args, **kwargs):
        """Transmet les informations de progression au thread graphique."""

        if len(args) == 1 and not kwargs:
            payload = args[0]
        elif kwargs and not args:
            payload = dict(kwargs)
        else:
            payload = {
                "args": args,
                "kwargs": kwargs,
            }

        self.progress.emit(payload)

    def run(self):
        try:
            result = self.service.install_model(
                self.model_id,
                cancel_event=self.cancel_event,
                progress_callback=self._on_progress,
                overwrite=True,
                include_optional=True,
            )

            self.completed.emit({
                "success": True,
                "result": result,
            })

        except Exception as exc:
            self.completed.emit({
                "success": False,
                "exception": str(exc),
            })


class _UltralyticsPrepareWorker(QThread):
    """Télécharge, exporte et valide un checkpoint hors du thread graphique."""

    progress = Signal(object)
    completed = Signal(object)

    def __init__(self, service, checkpoint, cancel_event, parent=None):
        super().__init__(parent)
        self.service = service
        self.checkpoint = checkpoint
        self.cancel_event = cancel_event

    def run(self):
        try:
            result = self.service.prepare_detector(
                self.checkpoint,
                cancel_event=self.cancel_event,
                progress_callback=self.progress.emit,
            )
            self.completed.emit({
                "success": True,
                "result": result,
            })
        except DownloadCancelled as exc:
            self.completed.emit({
                "success": False,
                "cancelled": True,
                "error": str(exc),
            })
        except Exception as exc:
            self.completed.emit({
                "success": False,
                "cancelled": False,
                "error": str(exc),
            })


class SettingsHandler:
    """Contrôleur des paramètres et de la gestion des modèles."""

    def __init__(
        self,
        parent,
        model_manager,
        duplicate_checker,
        app_settings,
    ):
        self.parent = parent
        self.model_manager = model_manager
        self.duplicate_checker = duplicate_checker
        self.app_settings = app_settings

        self.settings_dialog = None

        # Service indépendant du chargement des modèles en mémoire.
        self.model_management_service = None
        self.model_service_error = None

        # État du worker d'installation.
        self.install_thread = None
        self.install_worker = None
        self.install_cancel_event = None
        self.installing_model_id = None
        self._download_started_at = None

        # Téléchargement et préparation des checkpoints Ultralytics.
        self.ultralytics_prepare_worker = None
        self.ultralytics_prepare_cancel_event = None
        self.ultralytics_prepare_result = None

        self._dialog_signals_connected = False

    # ==================================================================
    # Initialisation du service de gestion des modèles
    # ==================================================================
    def _ensure_model_management_service(self) -> bool:
        """
        Initialise le service à partir du registre situé dans models/.

        Le service ne charge aucun modèle ONNX ou Pickle en mémoire.
        """

        if self.model_management_service is not None:
            return True

        if self.model_service_error:
            return False

        try:
            from fishid.services.model_management_service import (
                ModelManagementService,
            )

            project_root = Path(__file__).resolve().parents[2]
            models_dir = project_root / "models"

            if not models_dir.is_dir():
                raise FileNotFoundError(
                    f"Le dossier des modèles est introuvable : {models_dir}"
                )

            self.model_management_service = ModelManagementService(
                models_dir=models_dir
            )

            return True

        except Exception as exc:
            self.model_service_error = str(exc)

            return False

    # ==================================================================
    # Ouverture des paramètres
    # ==================================================================
    def show(self):
        if self.settings_dialog is None:
            self.settings_dialog = SettingsDialog(self.parent)
            self._connect_dialog_signals()

        self._load_current_settings()
        self.settings_dialog.update_active_detector_display(
            self.model_manager
        )

        self.settings_dialog.setStyleSheet(
            self.parent.styleSheet()
        )
        self.settings_dialog.ensurePolished()

        self._refresh_models()

        if self.settings_dialog.exec() == QDialog.Accepted:
            self._save_settings()
            return True

        return False

    def _connect_dialog_signals(self):
        """Connecte les signaux une seule fois."""

        if self._dialog_signals_connected:
            return

        dialog = self.settings_dialog

        dialog.refresh_models_button.clicked.connect(
            self._refresh_models
        )
        dialog.validate_model_button.clicked.connect(
            self._validate_selected_model
        )
        dialog.install_model_button.clicked.connect(
            self._install_selected_model
        )
        dialog.cancel_install_button.clicked.connect(
            self._cancel_installation
        )
        dialog.model_list.currentRowChanged.connect(
            self._on_model_selection_changed
        )
        dialog.ultralytics_download_button.clicked.connect(
            self._download_selected_ultralytics_model
        )
        dialog.ultralytics_cancel_button.clicked.connect(
            self._cancel_ultralytics_preparation
        )
        dialog.ultralytics_activate_button.clicked.connect(
            self._activate_selected_ultralytics_model
        )

        self._dialog_signals_connected = True

    # ==================================================================
    # Chargement et sauvegarde des paramètres
    # ==================================================================
    def _load_current_settings(self):
        dialog = self.settings_dialog
        settings = self.app_settings

        dialog.frame_spin.setValue(
            int(settings.get("frame_interval", 10))
        )
        dialog.conf_slider.setValue(
            int(settings.get("conf_threshold", 0.4) * 100)
        )
        dialog.anom_slider.setValue(
            int(settings.get("anomaly_threshold", 0.9) * 100)
        )

        dialog.theme_combo.setCurrentIndex(
            0 if settings.get("theme", "dark") == "dark" else 1
        )
        dialog.mode_combo.setCurrentIndex(
            0 if settings.get("mode", "fish") == "fish" else 1
        )

        dialog.save_checkbox.setChecked(
            settings.get("save_predictions", False)
        )
        dialog.save_mode_combo.setCurrentIndex(
            0 if settings.get("save_mode", "best") == "best" else 1
        )

        dialog.author_edit.setText(
            settings.get("report_author", "Vision Lab")
        )

        dialog.buffer_enabled_checkbox.setChecked(
            settings.get("buffer_enabled", True)
        )
        dialog.buffer_frames_spin.setValue(
            int(settings.get("buffer_frames", 60))
        )

        dialog.performance_monitoring_checkbox.setChecked(
            settings.get("performance_monitoring_enabled", False)
        )

        dialog.gpu_checkbox.setChecked(
            settings.get("use_gpu", False)
        )

        output_dir = settings.get("output_dir", "output")

        if self.duplicate_checker is not None:
            output_dir = str(self.duplicate_checker.output_dir)

        dialog.folder_edit.setText(output_dir)

    def _save_settings(self):
        dialog = self.settings_dialog

        self.app_settings["frame_interval"] = (
            dialog.frame_spin.value()
        )
        self.app_settings["conf_threshold"] = (
            dialog.conf_slider.value() / 100.0
        )
        self.app_settings["anomaly_threshold"] = (
            dialog.anom_slider.value() / 100.0
        )

        self.app_settings["save_predictions"] = (
            dialog.save_checkbox.isChecked()
        )
        self.app_settings["save_mode"] = (
            dialog.get_save_mode()
        )
        self.app_settings["report_author"] = (
            dialog.get_author()
        )

        self.app_settings["buffer_enabled"] = (
            dialog.get_buffer_enabled()
        )
        self.app_settings["buffer_frames"] = (
            dialog.get_buffer_frames()
        )

        self.app_settings["performance_monitoring_enabled"] = (
            dialog.get_performance_monitoring_enabled()
        )

        # Mémorise le modèle externe choisi comme candidat de recherche.
        # Cette préférence ne change pas le détecteur réellement chargé.
        if dialog.selected_external_model:
            self.app_settings["model_center_candidate"] = (
                dialog.selected_external_model.get("id")
                if isinstance(dialog.selected_external_model, dict)
                else str(dialog.selected_external_model)
            )

        new_folder = dialog.folder_edit.text().strip()

        if new_folder:
            self.app_settings["output_dir"] = new_folder

            if self.duplicate_checker is not None:
                self.duplicate_checker.set_output_dir(new_folder)

        new_mode = dialog.get_mode()

        if new_mode != self.app_settings.get("mode"):
            self.app_settings["mode"] = new_mode

        new_theme = dialog.get_theme()

        if new_theme != self.app_settings.get("theme"):
            self.app_settings["theme"] = new_theme
            self.parent.current_theme = new_theme
            self.parent.apply_theme()

        new_use_gpu = dialog.get_use_gpu()

        if new_use_gpu != self.app_settings.get("use_gpu"):
            self.app_settings["use_gpu"] = new_use_gpu

            try:
                self.model_manager.load_models(
                    use_gpu=new_use_gpu
                )

            except Exception as exc:
                QMessageBox.warning(
                    dialog,
                    "Chargement des modèles",
                    "Les paramètres ont été modifiés, mais le "
                    "chargement des modèles a rencontré une erreur :\n\n"
                    f"{exc}",
                )

        from fishid.controllers.app_controller import save_settings

        save_settings(self.app_settings)

    # ==================================================================
    # Utilitaires de lecture des résultats du service
    # ==================================================================
    @staticmethod
    def _value(obj: Any, key: str, default=None):
        if isinstance(obj, dict):
            return obj.get(key, default)

        return getattr(obj, key, default)

    @staticmethod
    def _format_value(value) -> str:
        if value is None:
            return "Non renseigné"

        if isinstance(value, (dict, list, tuple)):
            try:
                return json.dumps(
                    value,
                    ensure_ascii=False,
                    indent=2,
                    default=str,
                )
            except Exception:
                return str(value)

        return str(value)

    def _get_model_status(self, model_id: str):
        try:
            return self.model_management_service.get_installation_status(
                model_id
            )
        except Exception as exc:
            return {
                "installed": False,
                "error": str(exc),
            }

    def _is_model_installed(self, status) -> bool:
        if isinstance(status, bool):
            return status

        installed = self._value(status, "installed")

        if installed is not None:
            return bool(installed)

        installed = self._value(status, "is_installed")

        if installed is not None:
            return bool(installed)

        missing_files = self._value(status, "missing_files")

        if missing_files is not None:
            return len(missing_files) == 0

        status_text = str(
            self._value(status, "status", "")
        ).lower()

        return status_text in {
            "installed",
            "installé",
            "installe",
            "complete",
            "completed",
        }

    def _model_display_status(self, status) -> str:
        if self._is_model_installed(status):
            return "Installé"

        missing = self._value(status, "missing_files", [])

        if missing:
            return "Incomplet"

        error = self._value(status, "error")

        if error:
            return "Erreur"

        return "Absent"

    def _can_install_model(self, model_details, status) -> bool:
        """True only when every missing required file has a verified remote source."""
        model = self._value(model_details, "model", model_details)
        if not isinstance(model, dict):
            return False

        files = model.get("files", [])
        status_files = self._value(status, "files", [])
        local_states = {
            item.get("filename"): item
            for item in status_files
            if isinstance(item, dict)
        }

        for file_info in files:
            if not isinstance(file_info, dict) or not file_info.get("required", True):
                continue

            filename = file_info.get("filename")
            local_state = local_states.get(filename, {})
            if local_state.get("exists") is True:
                continue

            source = file_info.get("source") or model.get("source", {})
            if not isinstance(source, dict):
                return False

            provider = source.get("provider")
            checksum = source.get("sha256")
            if provider not in {"github", "huggingface", "direct_url", "url"}:
                return False
            if not isinstance(checksum, str) or len(checksum) != 64:
                return False

        return bool(files)

    # ==================================================================
    # Catalogue des modèles
    # ==================================================================
    def _refresh_models(self):
        dialog = self.settings_dialog

        if not self._ensure_model_management_service():
            dialog.set_model_entries([])
            dialog.model_status_label.setText(
                "Impossible d'initialiser le gestionnaire de modèles."
            )
            dialog.model_details_text.setPlainText(
                self.model_service_error or "Erreur inconnue."
            )
            dialog.reset_model_progress(
                "Catalogue indisponible."
            )
            return

        try:
            models = self.model_management_service.list_models()

            entries = []

            for model in models:
                model_id = (
                    self._value(model, "id")
                    or self._value(model, "model_id")
                )

                if not model_id:
                    continue

                status = self._get_model_status(model_id)

                entry = dict(model) if isinstance(model, dict) else {
                    "id": model_id,
                    "name": self._value(model, "name", model_id),
                }

                entry["display_status"] = (
                    self._model_display_status(status)
                )

                entries.append(entry)

            dialog.set_model_entries(entries)

            if not entries:
                dialog.model_status_label.setText(
                    "Aucun modèle n'est présent dans le catalogue."
                )
                dialog.model_details_text.clear()
                return

            self._on_model_selection_changed(
                dialog.model_list.currentRow()
            )

            dialog.reset_model_progress(
                f"{len(entries)} modèle(s) chargé(s) depuis le catalogue."
            )

        except Exception as exc:
            dialog.set_model_entries([])
            dialog.model_status_label.setText(
                "Erreur lors du chargement du catalogue."
            )
            dialog.model_details_text.setPlainText(str(exc))

    def _on_model_selection_changed(self, _row):
        dialog = self.settings_dialog

        if not self._ensure_model_management_service():
            return

        model_id = dialog.selected_model_id()

        if not model_id:
            return

        try:
            model = self.model_management_service.get_model_details(
                model_id
            )
            status = self._get_model_status(model_id)

            name = (
                self._value(model, "name")
                or self._value(model, "id")
                or model_id
            )

            display_status = self._model_display_status(status)

            details = [
                f"Identifiant : {model_id}",
                f"État : {display_status}",
                "",
                "Informations du catalogue :",
                self._format_value(model),
                "",
                "État des fichiers :",
                self._format_value(status),
            ]

            dialog.show_model_details(
                str(name),
                f"État de l'installation : {display_status}",
                "\n".join(details),
            )

            installable = self._can_install_model(model, status)
            dialog.install_model_button.setEnabled(
                not self._is_model_installed(status)
                and installable
                and self.install_thread is None
            )
            if not self._is_model_installed(status) and not installable:
                dialog.model_progress_label.setText(
                    "Ce modèle n'est pas téléchargeable depuis une Release vérifiée. "
                    "Les fichiers requis sont absents du dossier local ou ne disposent "
                    "pas d'une source distante avec SHA-256."
                )

            dialog.validate_model_button.setEnabled(
                self.install_thread is None
            )

        except Exception as exc:
            dialog.show_model_details(
                str(model_id),
                "Impossible de consulter ce modèle.",
                str(exc),
            )

    # ==================================================================
    # Validation d'un modèle
    # ==================================================================
    def _validate_selected_model(self):
        dialog = self.settings_dialog
        model_id = dialog.selected_model_id()

        if not model_id:
            QMessageBox.information(
                dialog,
                "Validation",
                "Sélectionnez d'abord un modèle.",
            )
            return

        if not self._ensure_model_management_service():
            return

        try:
            result = self.model_management_service.validate_model(
                model_id
            )

            valid = self._value(result, "valid")

            if valid is None:
                valid = self._value(result, "is_valid")

            if valid is None:
                valid = self._value(result, "success", False)

            errors = self._value(result, "errors", [])
            warnings = self._value(result, "warnings", [])
            messages = self._value(result, "messages", [])

            lines = [
                f"Modèle : {model_id}",
                "",
                f"Validation réussie : {'Oui' if valid else 'Non'}",
            ]

            if errors:
                lines.extend([
                    "",
                    "Erreurs :",
                    self._format_value(errors),
                ])

            if warnings:
                lines.extend([
                    "",
                    "Avertissements :",
                    self._format_value(warnings),
                ])

            if messages:
                lines.extend([
                    "",
                    "Messages :",
                    self._format_value(messages),
                ])

            if not errors and not warnings and not messages:
                lines.extend([
                    "",
                    "Résultat détaillé :",
                    self._format_value(result),
                ])

            dialog.model_details_text.setPlainText(
                "\n".join(lines)
            )

            if valid:
                dialog.model_progress_label.setText(
                    f"Validation réussie pour {model_id}."
                )
            else:
                dialog.model_progress_label.setText(
                    f"La validation de {model_id} a détecté un problème."
                )

        except Exception as exc:
            QMessageBox.warning(
                dialog,
                "Erreur de validation",
                str(exc),
            )

    # ==================================================================
    # Installation asynchrone
    # ==================================================================
    def _install_selected_model(self):
        dialog = self.settings_dialog
        model_id = dialog.selected_model_id()

        if not model_id:
            QMessageBox.information(
                dialog,
                "Installation",
                "Sélectionnez d'abord un modèle.",
            )
            return

        if not self._ensure_model_management_service():
            QMessageBox.warning(
                dialog,
                "Gestion des modèles",
                self.model_service_error or "Service indisponible.",
            )
            return

        if self.install_thread is not None:
            QMessageBox.information(
                dialog,
                "Installation en cours",
                "Une installation est déjà en cours.",
            )
            return

        answer = QMessageBox.question(
            dialog,
            "Confirmer l'installation",
            f"Voulez-vous installer le modèle « {model_id} » ?\n\n"
            "Les fichiers nécessaires seront résolus depuis les sources "
            "déclarées dans le catalogue, puis validés avant installation.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )

        if answer != QMessageBox.Yes:
            return

        self._start_installation(model_id)

    def _start_installation(self, model_id: str):
        dialog = self.settings_dialog

        self.installing_model_id = model_id
        self.install_cancel_event = threading.Event()
        self._download_started_at = time.monotonic()

        thread = QThread(self.parent)

        worker = _ModelInstallWorker(
            service=self.model_management_service,
            model_id=model_id,
            cancel_event=self.install_cancel_event,
        )

        worker.moveToThread(thread)

        thread.started.connect(worker.run)

        worker.progress.connect(
            self._on_install_progress,
            Qt.QueuedConnection,
        )

        worker.completed.connect(
            self._on_install_completed,
            Qt.QueuedConnection,
        )

        worker.completed.connect(thread.quit)
        worker.completed.connect(worker.deleteLater)

        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(self._on_install_thread_finished)

        self.install_thread = thread
        self.install_worker = worker

        dialog.set_model_busy(True)
        dialog.set_model_progress(
            f"Préparation de l'installation de {model_id}...",
            None,
        )

        thread.start()

    @staticmethod
    def _format_bytes(value):
        try:
            size = max(0.0, float(value))
        except (TypeError, ValueError):
            return "—"
        units = ("o", "Ko", "Mo", "Go", "To")
        for unit in units:
            if size < 1024 or unit == units[-1]:
                return f"{size:.1f} {unit}"
            size /= 1024
        return "—"

    def _on_install_progress(self, payload):
        """Affiche la progression réelle, le débit et le volume restant."""

        dialog = self.settings_dialog

        if isinstance(payload, dict) and "args" in payload:
            args = payload.get("args") or ()
            if len(args) == 2:
                payload = args

        if (
            isinstance(payload, (tuple, list))
            and len(payload) == 2
            and all(isinstance(value, (int, float)) for value in payload)
        ):
            received, total = payload
            elapsed = max(
                0.001,
                time.monotonic() - (self._download_started_at or time.monotonic()),
            )
            speed = received / elapsed
            speed_text = f"{self._format_bytes(speed)}/s"
            if total and total > 0:
                remaining = max(0, total - received)
                percent = int(min(100, received * 100 / total))
                eta_seconds = int(remaining / speed) if speed > 0 else None
                eta_text = (
                    f"{eta_seconds // 60:02d}:{eta_seconds % 60:02d}"
                    if eta_seconds is not None
                    else "—"
                )
                message = (
                    f"Téléchargement · {self._format_bytes(received)} / "
                    f"{self._format_bytes(total)} · {speed_text} · "
                    f"reste {self._format_bytes(remaining)} · ETA {eta_text}"
                )
            else:
                percent = None
                message = (
                    f"Téléchargement · {self._format_bytes(received)} reçus · "
                    f"{speed_text} · taille totale inconnue"
                )
            dialog.set_model_progress(message, percent)
            return

        message = "Installation en cours..."
        percent = None

        if isinstance(payload, dict):
            args = payload.get("args")
            kwargs = payload.get("kwargs")

            if args is not None:
                payload = args[0] if len(args) == 1 else args

            elif kwargs is not None:
                payload = kwargs

            else:
                message = (
                    payload.get("message")
                    or payload.get("status")
                    or payload.get("filename")
                    or message
                )

                percent = payload.get("percent")

                if percent is None:
                    percent = payload.get("percentage")

                if percent is None:
                    percent = payload.get("progress")

                if percent is None:
                    current = payload.get("current")
                    total = payload.get("total")

                    if (
                        isinstance(current, (int, float))
                        and isinstance(total, (int, float))
                        and total > 0
                    ):
                        percent = int(current * 100 / total)

                if percent is not None:
                    try:
                        percent = int(percent)
                    except (TypeError, ValueError):
                        percent = None

                dialog.set_model_progress(message, percent)
                return

        if isinstance(payload, (tuple, list)):
            if len(payload) >= 3:
                current, total, text = payload[:3]

                message = str(text)

                if (
                    isinstance(current, (int, float))
                    and isinstance(total, (int, float))
                    and total > 0
                ):
                    percent = int(current * 100 / total)

            elif len(payload) == 2:
                message = str(payload[0])

                try:
                    percent = int(payload[1])
                except (TypeError, ValueError):
                    percent = None

            elif len(payload) == 1:
                message = str(payload[0])

        elif isinstance(payload, str):
            message = payload

        elif isinstance(payload, (int, float)):
            percent = int(payload)

        dialog.set_model_progress(message, percent)

    def _on_install_completed(self, payload):
        """Traite le résultat renvoyé par le worker."""

        dialog = self.settings_dialog

        if not isinstance(payload, dict):
            dialog.set_model_progress(
                "Le worker a renvoyé un résultat inattendu.",
                0,
            )
            return

        if not payload.get("success"):
            error = payload.get(
                "exception",
                "Erreur inconnue pendant l'installation.",
            )

            dialog.set_model_progress(
                f"Échec de l'installation : {error}",
                0,
            )

            QMessageBox.warning(
                dialog,
                "Échec de l'installation",
                str(error),
            )

            return

        result = payload.get("result")
        success = self._value(result, "success", False)

        cancelled = self._value(result, "cancelled", False)

        if cancelled:
            message = "Installation annulée."
            percent = 0

        elif success:
            message = (
                self._value(result, "message")
                or "Installation terminée."
            )
            percent = 100

        else:
            errors = self._value(result, "errors", [])
            message = (
                self._value(result, "message")
                or "L'installation n'a pas abouti."
            )

            if errors:
                message = (
                    f"{message}\n\n"
                    f"Détails : {self._format_value(errors)}"
                )

            percent = 0

        dialog.set_model_progress(
            str(message),
            percent,
        )

        if success:
            QMessageBox.information(
                dialog,
                "Installation terminée",
                str(message),
            )
        elif not cancelled:
            QMessageBox.warning(
                dialog,
                "Installation incomplète",
                str(message),
            )

        # Le catalogue sera actualisé après la fin effective du thread.
        # Cela évite de lancer une deuxième opération sur le même service.

    def _cancel_installation(self):
        if self.install_cancel_event is None:
            return

        if self.install_cancel_event.is_set():
            return

        self.install_cancel_event.set()

        self.settings_dialog.set_model_progress(
            "Annulation demandée. Attente de l'arrêt sécurisé...",
            None,
        )

        self.settings_dialog.cancel_install_button.setEnabled(False)

    def _on_install_thread_finished(self):
        """Libère les références et actualise l'état du catalogue."""

        self.install_thread = None
        self.install_worker = None
        self.install_cancel_event = None

        model_id = self.installing_model_id
        self.installing_model_id = None

        if self.settings_dialog is not None:
            self.settings_dialog.set_model_busy(False)

            self._refresh_models()

            if model_id:
                self._on_model_selection_changed(
                    self.settings_dialog.model_list.currentRow()
                )

    # ==================================================================
    # Téléchargement et activation des détecteurs Ultralytics
    # ==================================================================
    def _download_selected_ultralytics_model(self):
        dialog = self.settings_dialog
        model = dialog._selected_external_model()
        checkpoint = dialog.selected_external_checkpoint()

        if not model or not checkpoint:
            QMessageBox.information(
                dialog,
                "Téléchargement du détecteur",
                "Sélectionnez une architecture et un checkpoint de détection.",
            )
            return

        if checkpoint not in model.get("detection_checkpoints", []):
            QMessageBox.warning(
                dialog,
                "Checkpoint indisponible",
                "Ce checkpoint n'est pas déclaré comme poids de détection pour cette architecture.",
            )
            return

        if (
            self.ultralytics_prepare_worker is not None
            and self.ultralytics_prepare_worker.isRunning()
        ):
            return

        confirmation = QMessageBox.question(
            dialog,
            "Télécharger les poids Ultralytics",
            f"Télécharger « {checkpoint} » depuis les assets officiels Ultralytics, "
            "vérifier son SHA-256, l'exporter en ONNX et le tester dans Vision Lab ?\n\n"
            "Attention : ces poids préentraînés sont génériques. Ils ne sont pas "
            "spécialisés pour les poissons ou les scènes sous-marines. Un entraînement "
            "ou un fine-tuning sur vos propres données peut être nécessaire.\n\n"
            "Licence : Ultralytics indique que l'utilisation de son code et de ses "
            "modèles relève de l'AGPL-3.0 ou d'une licence Enterprise selon votre "
            "mode d'utilisation. Vérifiez les conditions applicables à votre projet "
            "avant de continuer.\n\n"
            "Le téléchargement ne remplacera pas le détecteur actif.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if confirmation != QMessageBox.Yes:
            return

        try:
            from fishid.services.ultralytics_detector_service import (
                UltralyticsDetectorService,
            )

            service = UltralyticsDetectorService(
                models_dir=self.model_manager.user_models_dir
            )
        except Exception as exc:
            QMessageBox.warning(
                dialog,
                "Service de téléchargement indisponible",
                str(exc),
            )
            return

        self.ultralytics_prepare_cancel_event = threading.Event()
        self.ultralytics_prepare_result = None
        worker = _UltralyticsPrepareWorker(
            service=service,
            checkpoint=checkpoint,
            cancel_event=self.ultralytics_prepare_cancel_event,
            parent=dialog,
        )
        worker.progress.connect(
            self._on_ultralytics_prepare_progress,
            Qt.QueuedConnection,
        )
        worker.completed.connect(
            self._on_ultralytics_prepare_completed,
            Qt.QueuedConnection,
        )
        worker.finished.connect(
            self._on_ultralytics_prepare_finished,
            Qt.QueuedConnection,
        )

        self.ultralytics_prepare_worker = worker
        dialog.set_ultralytics_prepare_busy(True)
        dialog.set_ultralytics_prepare_progress(
            f"Préparation de {checkpoint} : récupération de la Release officielle…",
            None,
        )
        worker.start()

    def _on_ultralytics_prepare_progress(self, payload):
        dialog = self.settings_dialog
        if not isinstance(payload, dict):
            return

        message = payload.get("message") or "Préparation du détecteur en cours…"
        percent = payload.get("percent")
        if percent is not None:
            try:
                percent = int(percent)
            except (TypeError, ValueError):
                percent = None

        received = payload.get("received")
        total = payload.get("total")
        if isinstance(received, (int, float)) and isinstance(total, (int, float)) and total > 0:
            message = (
                f"{message} · {self._format_bytes(received)} / "
                f"{self._format_bytes(total)}"
            )

        dialog.set_ultralytics_prepare_progress(message, percent)

    def _on_ultralytics_prepare_completed(self, payload):
        dialog = self.settings_dialog
        if not isinstance(payload, dict):
            dialog.set_ultralytics_prepare_progress(
                "Le service de préparation a renvoyé un résultat inattendu.",
                0,
            )
            return

        if payload.get("success"):
            result = payload.get("result") or {}
            self.ultralytics_prepare_result = result
            checkpoint = result.get("checkpoint")
            onnx_path = result.get("onnx_path")
            try:
                dialog.set_prepared_detector(checkpoint, onnx_path)
            except Exception as exc:
                dialog.set_ultralytics_prepare_progress(
                    f"Le modèle a été installé, mais son affichage a échoué : {exc}",
                    100,
                )
                return

            message = (
                f"{checkpoint} a été téléchargé, exporté en ONNX et validé "
                "avec le runtime Vision Lab. Il n'est pas encore activé."
            )
            dialog.set_ultralytics_prepare_progress(message, 100)
            if dialog.isVisible():
                QMessageBox.information(
                    dialog,
                    "Détecteur préparé",
                    message,
                )
            elif hasattr(self.parent, "app_status"):
                self.parent.app_status.set_ready(message)
            return

        error = payload.get("error") or "Erreur inconnue."
        if payload.get("cancelled"):
            message = "Préparation annulée. Les fichiers temporaires ont été supprimés."
            dialog.set_ultralytics_prepare_progress(message, 0)
        else:
            message = f"Préparation impossible : {error}"
            dialog.set_ultralytics_prepare_progress(message, 0)
            if dialog.isVisible():
                QMessageBox.warning(
                    dialog,
                    "Échec du téléchargement ou de l'export",
                    message,
                )

    def _on_ultralytics_prepare_finished(self):
        worker = self.ultralytics_prepare_worker
        self.ultralytics_prepare_worker = None
        self.ultralytics_prepare_cancel_event = None

        if self.settings_dialog is not None:
            self.settings_dialog.set_ultralytics_prepare_busy(False)

        if worker is not None:
            worker.deleteLater()

    def _cancel_ultralytics_preparation(self):
        cancel_event = self.ultralytics_prepare_cancel_event
        if cancel_event is None or cancel_event.is_set():
            return

        cancel_event.set()
        self.settings_dialog.ultralytics_cancel_button.setEnabled(False)
        self.settings_dialog.set_ultralytics_prepare_progress(
            "Annulation demandée. Si l'export ONNX est déjà lancé, il se terminera "
            "avant que les fichiers temporaires soient supprimés.",
            None,
        )

    def _activate_selected_ultralytics_model(self):
        dialog = self.settings_dialog
        checkpoint = dialog.selected_external_checkpoint()
        onnx_path = dialog.prepared_detector_path(checkpoint)

        if not onnx_path:
            QMessageBox.information(
                dialog,
                "Détecteur non préparé",
                "Téléchargez et préparez d'abord le checkpoint sélectionné.",
            )
            return

        if self.ultralytics_prepare_worker is not None and self.ultralytics_prepare_worker.isRunning():
            QMessageBox.information(
                dialog,
                "Préparation en cours",
                "Attendez la fin de la préparation avant d'activer un détecteur.",
            )
            return

        # Stoppe les callbacks d'inférence avant de remplacer la session ONNX.
        video_handler = getattr(self.parent, "video_handler", None)
        if video_handler is not None:
            video_handler.stop_processing()

        try:
            activated = self.model_manager.activate_detector(
                onnx_path,
                use_gpu=bool(self.app_settings.get("use_gpu", False)),
            )
        except Exception as exc:
            activated = False
            error = str(exc)
        else:
            error = self.model_manager.get_model_errors().get(
                "yolo",
                "Le gestionnaire de modèles n'a pas confirmé l'activation.",
            )

        if not activated:
            QMessageBox.warning(
                dialog,
                "Activation refusée",
                "Le nouveau détecteur n'a pas été activé. Le détecteur précédent "
                "est conservé.\n\n"
                f"Détails : {error}",
            )
            return

        relative_path = self.model_manager.get_active_detector_relative_path()
        self.app_settings["active_detector_model"] = relative_path

        from fishid.controllers.app_controller import save_settings
        save_settings(self.app_settings)

        dialog.update_active_detector_display(self.model_manager)
        message = (
            f"{checkpoint} est maintenant le détecteur actif de Vision Lab. "
            "La vidéo a été mise en pause ; relancez l'analyse pour utiliser le nouveau modèle."
        )
        dialog.ultralytics_prepare_status.setText(message)
        if hasattr(self.parent, "app_status"):
            self.parent.app_status.set_ready(
                f"Détecteur actif : {self.model_manager.get_active_detector_name()}"
            )

        QMessageBox.information(
            dialog,
            "Détecteur activé",
            message,
        )

    def shutdown(self, timeout_ms=30000) -> bool:
        """Annule et attend le worker externe avant la fermeture de l'application."""

        worker = self.ultralytics_prepare_worker
        if worker is None:
            return True

        if worker.isRunning():
            if self.ultralytics_prepare_cancel_event is not None:
                self.ultralytics_prepare_cancel_event.set()
            if not worker.wait(max(1, int(timeout_ms))):
                return False

        self.ultralytics_prepare_worker = None
        self.ultralytics_prepare_cancel_event = None
        worker.deleteLater()
        return True

    # ==================================================================
    # Fin du contrôleur
    # ==================================================================
