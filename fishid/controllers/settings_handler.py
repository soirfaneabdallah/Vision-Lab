
# fishid/controllers/settings_handler.py

from __future__ import annotations

import json
import shutil
import threading
import time
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QThread, Signal, Qt
from PySide6.QtWidgets import QDialog, QMessageBox

from fishid.ui.settings_dialog import SettingsDialog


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

        self._dialog_signals_connected = False

    # ==================================================================
    # Initialisation du service de gestion des modèles
    # ==================================================================
    def _ensure_model_management_service(self) -> bool:
        """Initialise le catalogue dans le stockage utilisateur inscriptible.

        Le répertoire PyInstaller peut être situé dans Program Files et ne doit
        jamais servir de destination aux téléchargements. Le registre et les
        petits fichiers de modèles intégrés sont copiés dans la bibliothèque
        locale de l'utilisateur ; le sidecar DINOv2 volumineux reste distant
        et conserve sa vérification SHA-256.
        """
        if self.model_management_service is not None:
            return True
        if self.model_service_error:
            return False

        try:
            from fishid.services.model_management_service import (
                ModelManagementService,
            )

            bundled_models_dir = Path(
                self.model_manager.models_dir
            ).expanduser().resolve()
            user_models_dir = Path(
                self.model_manager.user_models_dir
            ).expanduser().resolve()

            if not bundled_models_dir.is_dir():
                raise FileNotFoundError(
                    f"Le dossier des modèles intégrés est introuvable : "
                    f"{bundled_models_dir}"
                )

            registry_source = bundled_models_dir / "registry.json"
            if not registry_source.is_file():
                raise FileNotFoundError(
                    f"Registre intégré introuvable : {registry_source}"
                )

            user_models_dir.mkdir(parents=True, exist_ok=True)

            # Le registre est une ressource de l'application : actualiser sa
            # copie locale à chaque ouverture du service.
            registry_target = user_models_dir / "registry.json"
            if registry_source.resolve() != registry_target.resolve():
                shutil.copy2(registry_source, registry_target)

            # Préparer les modèles intégrés légers déclarés comme ressources
            # locales dans registry.json. Le sidecar DINOv2 (environ 84 Mio)
            # n'est pas dupliqué : sa source GitHub vérifiée reste la référence.
            try:
                registry = json.loads(
                    registry_source.read_text(encoding="utf-8")
                )
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise RuntimeError(
                    f"Lecture du registre intégré impossible : {exc}"
                ) from exc

            required_local_names = {
                str(file_info.get("filename"))
                for model in registry.get("models", [])
                if isinstance(model, dict)
                for file_info in model.get("files", [])
                if isinstance(file_info, dict)
                and file_info.get("filename")
                and not isinstance(file_info.get("source"), dict)
            }
            required_local_names.add("classifier_waste_direct.json")

            for filename in sorted(required_local_names):
                source = bundled_models_dir / filename
                destination = user_models_dir / filename
                if source.is_file() and not destination.exists():
                    shutil.copy2(source, destination)

            self.model_management_service = ModelManagementService(
                models_dir=user_models_dir
            )
            return True

        except Exception as exc:
            self.model_service_error = str(exc)
            return False

    # Ouverture des paramètres
    # ==================================================================
    def show(self):
        if self.settings_dialog is None:
            self.settings_dialog = SettingsDialog(self.parent)
            self._connect_dialog_signals()

        self.settings_dialog.setStyleSheet(
            self.parent.styleSheet()
        )
        self.settings_dialog.ensurePolished()
        self._load_current_settings()
        self.settings_dialog.update_active_detector_display(
            self.model_manager
        )

        self._refresh_models()
        self._refresh_installed_model_versions()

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
        dialog.model_pipeline_combo.currentIndexChanged.connect(
            self._refresh_installed_model_versions
        )
        dialog.activate_model_version_button.clicked.connect(
            self._activate_selected_model_version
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
        dialog.event_gap_spin.setValue(int(settings.get("event_gap_frames", 5)))
        dialog.review_each_prediction_checkbox.setChecked(
            bool(settings.get("review_each_prediction", False))
        )
        dialog.conf_slider.setValue(
            int(settings.get("conf_threshold", 0.4) * 100)
        )
        dialog.anom_slider.setValue(
            int(settings.get("anomaly_threshold", 0.9) * 100)
        )

        dialog.set_theme(settings.get("theme", "dark"))
        dialog.set_mode(settings.get("mode", "fish"))

        dialog.save_checkbox.setChecked(
            settings.get("save_predictions", False)
        )
        dialog.save_mode_combo.setCurrentIndex(
            0 if settings.get("save_mode", "best") == "best" else 1
        )

        dialog.author_edit.setText(
            settings.get("report_author", "Vision Lab")
        )
        dialog.research_institution_edit.setText(
            settings.get("research_institution", "")
        )
        dialog.research_project_edit.setText(
            settings.get("research_project", "")
        )
        dialog.research_dataset_edit.setText(
            settings.get("research_dataset", "")
        )
        dialog.research_protocol_edit.setText(
            settings.get("research_protocol", "")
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
        self.app_settings["event_gap_frames"] = dialog.event_gap_spin.value()
        self.app_settings["review_each_prediction"] = (
            dialog.review_each_prediction_checkbox.isChecked()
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
        research_metadata = dialog.get_research_metadata()
        self.app_settings["research_institution"] = research_metadata["institution"]
        self.app_settings["research_project"] = research_metadata["project"]
        self.app_settings["research_dataset"] = research_metadata["dataset"]
        self.app_settings["research_protocol"] = research_metadata["protocol"]

        self.app_settings["buffer_enabled"] = (
            dialog.get_buffer_enabled()
        )
        self.app_settings["buffer_frames"] = (
            dialog.get_buffer_frames()
        )
        self.app_settings["performance_monitoring_enabled"] = (
            dialog.get_performance_monitoring_enabled()
        )

        # Nettoie une ancienne préférence du catalogue générique.
        self.app_settings.pop("model_center_candidate", None)

        new_folder = dialog.folder_edit.text().strip()
        current_folder = str(self.app_settings.get("output_dir", "") or "")

        if new_folder and new_folder != current_folder:
            apply_output_dir = getattr(self.parent, "_apply_output_dir", None)
            if callable(apply_output_dir):
                if not apply_output_dir(new_folder):
                    dialog.folder_edit.setText(current_folder)
            else:
                self.app_settings["output_dir"] = new_folder
                if self.duplicate_checker is not None:
                    self.duplicate_checker.set_output_dir(new_folder)

        new_mode = dialog.get_mode()

        if new_mode != self.app_settings.get("mode"):
            # Ne pas modifier uniquement le dictionnaire des préférences :
            # le pipeline vidéo et le panneau « Analyse en cours » doivent
            # recevoir le même changement immédiatement.
            apply_mode = getattr(self.parent, "_set_mode", None)
            if callable(apply_mode):
                apply_mode(new_mode)
            else:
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

    def _synchronize_runtime_model_references(self) -> None:
        """Refresh objects cached by the video viewer after a model reload."""
        video_handler = getattr(self.parent, "video_handler", None)
        if video_handler is not None:
            video_handler.direct_classifier = (
                self.model_manager.get_waste_direct_classifier()
            )

        viewer = getattr(self.parent, "viewer", None)
        names_callback = getattr(self.parent, "_current_model_class_names", None)
        if viewer is not None and callable(names_callback):
            viewer.set_class_names(names_callback())

    # ==================================================================
    # Versions installées et activation par pipeline
    # ==================================================================
    def _refresh_installed_model_versions(self, *_args):
        dialog = self.settings_dialog
        store = getattr(self.model_manager, "version_store", None)
        if store is None:
            dialog.set_installed_model_versions([], "fish", None)
            dialog.model_version_status_label.setText(
                "Le stockage des versions n'est pas disponible."
            )
            return

        pipeline = dialog.selected_model_pipeline() or "fish"
        try:
            entries = store.list_installed(pipeline)
            active = store.get_selection().get(pipeline)
            dialog.set_installed_model_versions(entries, pipeline, active)
        except Exception as exc:
            dialog.set_installed_model_versions([], pipeline, None)
            dialog.model_version_status_label.setText(
                f"Impossible de lire les versions installées : {exc}"
            )

    def _activate_selected_model_version(self):
        dialog = self.settings_dialog
        store = getattr(self.model_manager, "version_store", None)
        pipeline = dialog.selected_model_pipeline()
        version = dialog.selected_model_version()
        if store is None or not pipeline:
            return

        video_handler = getattr(self.parent, "video_handler", None)
        processing = getattr(video_handler, "is_processing", False)
        if callable(processing):
            try:
                processing = processing()
            except Exception:
                processing = False
        if processing:
            QMessageBox.warning(
                dialog,
                "Traitement en cours",
                "Arrêtez le traitement vidéo avant de changer de version de modèle.",
            )
            return

        previous = store.get_selection()
        try:
            if version is None:
                selection = store.get_selection()
                selection.pop(pipeline, None)
                store.restore_selection(selection)
            else:
                store.set_active(pipeline, version)
            loaded = self.model_manager.load_models(
                use_gpu=bool(self.app_settings.get("use_gpu", False))
            )
            states = self.model_manager.get_model_states()
            pipeline_ready = (
                bool(states.get("dinov2")) and bool(states.get("fish"))
                if pipeline == "fish"
                else bool(states.get("waste_direct"))
            )
            if (
                not loaded
                or not pipeline_ready
                or store.get_selection().get(pipeline) != version
            ):
                raise RuntimeError(
                    "Le runtime n'a pas confirmé le chargement complet du pipeline "
                    + ("poissons." if pipeline == "fish" else "déchets.")
                )
        except Exception as exc:
            try:
                store.restore_selection(previous)
                self.model_manager.load_models(
                    use_gpu=bool(self.app_settings.get("use_gpu", False))
                )
                self._synchronize_runtime_model_references()
            except Exception:
                pass
            QMessageBox.warning(
                dialog,
                "Activation impossible",
                "La nouvelle version n'a pas pu être chargée. "
                "La sélection précédente a été restaurée.\n\n"
                + str(exc),
            )
            self._refresh_installed_model_versions()
            return

        active_label = (
            f"version {version}"
            if version is not None
            else "modèle intégré"
        )
        self._synchronize_runtime_model_references()
        dialog.model_version_status_label.setText(
            f"{active_label.capitalize()} activé pour le pipeline "
            + ("Poissons." if pipeline == "fish" else "Déchets.")
        )
        dialog.update_active_detector_display(self.model_manager)
        self._refresh_installed_model_versions()
        status_bar = getattr(self.parent, "app_status", None)
        if status_bar is not None and hasattr(status_bar, "set_ready"):
            status_bar.set_ready(
                f"Modèle {pipeline} {active_label} activé."
            )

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
            self._refresh_installed_model_versions()

            if model_id:
                self._on_model_selection_changed(
                    self.settings_dialog.model_list.currentRow()
                )

    def shutdown(self, timeout_ms=30000) -> bool:
        """Annule proprement une installation d'un modèle Vision Lab en cours."""

        thread = self.install_thread
        if thread is None or not thread.isRunning():
            return True

        if self.install_cancel_event is not None:
            self.install_cancel_event.set()

        return bool(thread.wait(max(1, int(timeout_ms))))

    # ==================================================================
    # Fin du contrôleur
    # ==================================================================
