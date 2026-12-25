
# fishid/ui/settings_dialog.py

import html
import json
from pathlib import Path

from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QComboBox,
    QCheckBox,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QSlider,
    QDialogButtonBox,
    QFileDialog,
    QGroupBox,
    QMessageBox,
    QFrame,
    QListWidget,
    QListWidgetItem,
    QStackedWidget,
    QWidget,
    QProgressBar,
    QTextEdit,
    QTextBrowser,
    QScrollArea,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QAbstractItemView,
    QSplitter,
)
from PySide6.QtCore import Qt, QThread, Signal, QTimer
from PySide6.QtGui import QPalette
from fishid.utils import add_logo_to_dialog


class _ReleaseCatalogWorker(QThread):
    completed = Signal(object)

    def run(self):
        try:
            from fishid.services.release_catalog_service import fetch_vision_lab_releases
            data = fetch_vision_lab_releases()
            self.completed.emit({"success": True, "data": data})
        except Exception as exc:
            self.completed.emit({"success": False, "error": str(exc)})


class _UltralyticsCatalogWorker(QThread):
    completed = Signal(object)

    def run(self):
        try:
            from fishid.services.ultralytics_catalog_service import fetch_ultralytics_model_catalog
            self.completed.emit({"success": True, "data": fetch_ultralytics_model_catalog()})
        except Exception as exc:
            self.completed.emit({"success": False, "error": str(exc)})


class _HardwareDiagnosticWorker(QThread):
    """Collecte les informations matérielles hors du thread graphique."""

    completed = Signal(object)

    def run(self):
        try:
            from fishid.core.diagnostics import collect_diagnostics
            from fishid.core.model_recommender import recommend_yolo_models

            report = collect_diagnostics(
                include_hardware=True,
                consent=True,
            )
            hardware = report.get("hardware", {})
            recommendations = recommend_yolo_models(hardware)

            self.completed.emit({
                "success": True,
                "hardware": hardware,
                "recommendations": recommendations,
            })
        except Exception as exc:
            self.completed.emit({
                "success": False,
                "error": str(exc),
            })


class SettingsDialog(QDialog):
    """Fenêtre de configuration de Vision Lab."""

    def __init__(self, parent=None):
        super().__init__(parent)

        self.setWindowTitle("Paramètres")
        self.setMinimumSize(1024, 680)
        self.resize(1280, 780)

        add_logo_to_dialog(self)

        self._model_items = {}
        self._all_model_entries = []
        self._release_worker = None
        self._ultralytics_worker = None
        self._hardware_worker = None
        self._ultralytics_models = []
        self._prepared_detector_paths = {}
        self._ultralytics_prepare_busy = False
        self.selected_external_model = None
        if parent is not None and hasattr(parent, "app_settings"):
            self.selected_external_model = parent.app_settings.get("model_center_candidate")
        self._ultralytics_last_refresh = None
        self._ultralytics_catalog_state = "À actualiser"
        self._hardware_diagnostic_status = "À la demande"
        self._release_catalog_status = "À actualiser"

        layout = QVBoxLayout(self)
        layout.setSpacing(16)
        layout.setContentsMargins(20, 20, 20, 20)

        # ================================================================
        # SECTION 1 : Général
        # ================================================================
        general_group = QGroupBox("Général")
        general_layout = QVBoxLayout(general_group)
        general_layout.setSpacing(12)

        mode_layout = QHBoxLayout()
        mode_layout.addWidget(QLabel("Mode :"))

        self.mode_combo = QComboBox()
        self.mode_combo.addItems(["Poissons", "Déchets"])
        self.mode_combo.setMinimumWidth(160)

        mode_layout.addWidget(self.mode_combo)
        mode_layout.addStretch()
        general_layout.addLayout(mode_layout)

        theme_layout = QHBoxLayout()
        theme_layout.addWidget(QLabel("Thème :"))

        self.theme_combo = QComboBox()
        self.theme_combo.addItems(["Sombre", "Clair"])
        self.theme_combo.setMinimumWidth(160)

        theme_layout.addWidget(self.theme_combo)
        theme_layout.addStretch()
        general_layout.addLayout(theme_layout)

        author_layout = QHBoxLayout()
        author_layout.addWidget(QLabel("Auteur du rapport :"))

        self.author_edit = QLineEdit()
        self.author_edit.setPlaceholderText("Nom de l'auteur")

        author_layout.addWidget(self.author_edit)
        general_layout.addLayout(author_layout)

        # ================================================================
        # SECTION 2 : Sauvegarde
        # ================================================================
        save_group = QGroupBox("Sauvegarde des images")
        save_layout = QVBoxLayout(save_group)
        save_layout.setSpacing(12)

        self.save_checkbox = QCheckBox(
            "Enregistrer les images de prédiction"
        )
        save_layout.addWidget(self.save_checkbox)

        save_mode_layout = QHBoxLayout()
        save_mode_layout.addWidget(QLabel("Mode de sauvegarde :"))

        self.save_mode_combo = QComboBox()
        self.save_mode_combo.addItems([
            "Meilleure image par individu",
            "Toutes les occurrences",
        ])
        self.save_mode_combo.setMinimumWidth(180)

        save_mode_layout.addWidget(self.save_mode_combo)
        save_mode_layout.addStretch()
        save_layout.addLayout(save_mode_layout)

        folder_layout = QHBoxLayout()
        folder_layout.addWidget(QLabel("Dossier :"))

        self.folder_edit = QLineEdit()
        self.folder_edit.setPlaceholderText("Choisir un dossier...")
        folder_layout.addWidget(self.folder_edit)

        browse_btn = QPushButton("Parcourir...")
        browse_btn.setProperty("class", "controlButton")
        browse_btn.clicked.connect(self._browse_folder)

        folder_layout.addWidget(browse_btn)
        save_layout.addLayout(folder_layout)

        # ================================================================
        # SECTION 3 : Analyse
        # ================================================================
        analysis_group = QGroupBox("Analyse")
        analysis_layout = QVBoxLayout(analysis_group)
        analysis_layout.setSpacing(12)

        interval_layout = QHBoxLayout()
        interval_layout.addWidget(QLabel("Intervalle d'analyse :"))

        self.frame_spin = QSpinBox()
        self.frame_spin.setRange(1, 30)
        self.frame_spin.setSuffix(" frames")

        interval_layout.addWidget(self.frame_spin)
        interval_layout.addStretch()
        analysis_layout.addLayout(interval_layout)

        conf_layout = QHBoxLayout()
        conf_layout.addWidget(
            QLabel("Seuil de confiance classification :")
        )

        self.conf_slider = QSlider(Qt.Horizontal)
        self.conf_slider.setRange(10, 99)

        self.conf_label = QLabel("40%")
        self.conf_label.setFixedWidth(35)
        self.conf_label.setAlignment(Qt.AlignCenter)

        self.conf_slider.valueChanged.connect(
            lambda value: self.conf_label.setText(f"{value}%")
        )

        conf_layout.addWidget(self.conf_slider)
        conf_layout.addWidget(self.conf_label)
        analysis_layout.addLayout(conf_layout)

        anom_layout = QHBoxLayout()
        anom_layout.addWidget(
            QLabel("Seuil d'anomalie (score < seuil → Inconnu) :")
        )

        self.anom_slider = QSlider(Qt.Horizontal)
        self.anom_slider.setRange(50, 99)

        self.anom_label = QLabel("90%")
        self.anom_label.setFixedWidth(35)
        self.anom_label.setAlignment(Qt.AlignCenter)

        self.anom_slider.valueChanged.connect(
            lambda value: self.anom_label.setText(f"{value}%")
        )

        anom_layout.addWidget(self.anom_slider)
        anom_layout.addWidget(self.anom_label)
        analysis_layout.addLayout(anom_layout)

        # ================================================================
        # SECTION 4 : Buffer
        # ================================================================
        buffer_group = QGroupBox("Pré-traitement (Buffer)")
        buffer_layout = QVBoxLayout(buffer_group)
        buffer_layout.setSpacing(12)

        self.buffer_enabled_checkbox = QCheckBox(
            "Activer le pré-traitement des frames (buffer)"
        )
        self.buffer_enabled_checkbox.setToolTip(
            "Prétraite les frames en avance pour une lecture plus fluide "
            "sur les machines lentes."
        )
        buffer_layout.addWidget(self.buffer_enabled_checkbox)

        buffer_frames_layout = QHBoxLayout()
        buffer_frames_layout.addWidget(
            QLabel("Nombre de frames à pré-traiter :")
        )

        self.buffer_frames_spin = QSpinBox()
        self.buffer_frames_spin.setRange(15, 300)
        self.buffer_frames_spin.setSuffix(" frames")
        self.buffer_frames_spin.setToolTip(
            "Une valeur élevée augmente le temps de démarrage, "
            "mais peut rendre la lecture plus fluide."
        )

        buffer_frames_layout.addWidget(self.buffer_frames_spin)
        buffer_frames_layout.addStretch()
        buffer_layout.addLayout(buffer_frames_layout)

        # ================================================================
        # SECTION 5 : Matériel et surveillance
        # ================================================================
        advanced_group = QGroupBox("Avancé")
        advanced_layout = QVBoxLayout(advanced_group)
        advanced_layout.setSpacing(12)

        gpu_available = self._check_gpu_available()

        self.gpu_checkbox = QCheckBox(
            "Utiliser le GPU (accélération matérielle si disponible)"
        )
        advanced_layout.addWidget(self.gpu_checkbox)

        self.gpu_info_label = QLabel("")
        self.gpu_info_label.setWordWrap(True)
        self._update_gpu_info(gpu_available)
        advanced_layout.addWidget(self.gpu_info_label)

        self.gpu_checkbox.toggled.connect(self._on_gpu_toggled)

        advanced_layout.addSpacing(12)

        self.performance_monitoring_checkbox = QCheckBox(
            "Activer la surveillance des performances"
        )
        self.performance_monitoring_checkbox.setToolTip(
            "Autorise la collecte locale des indicateurs de performance "
            "pendant l'utilisation de Vision Lab."
        )
        advanced_layout.addWidget(
            self.performance_monitoring_checkbox
        )

        monitoring_info = QLabel(
            "La surveillance des performances est désactivée par défaut. "
            "Elle pourra être utilisée pour suivre les ressources système "
            "et les performances d'inférence."
        )
        monitoring_info.setWordWrap(True)
        monitoring_info.setObjectName("muted")
        advanced_layout.addWidget(monitoring_info)

        advanced_layout.addSpacing(8)

        diagnostic_info = QLabel(
            "Le diagnostic matériel sera lancé séparément, uniquement "
            "à la demande de l'utilisateur. Aucun diagnostic GPU ou "
            "matériel n'est déclenché automatiquement par cette fenêtre."
        )
        diagnostic_info.setWordWrap(True)
        diagnostic_info.setObjectName("muted")
        advanced_layout.addWidget(diagnostic_info)

        # ================================================================
        # SECTION 6 : Gestion des modèles
        # ================================================================
        models_group = QGroupBox("Gestion des modèles")
        models_group.setObjectName("modelCenterContainer")
        models_layout = QVBoxLayout(models_group)
        models_layout.setSpacing(10)

        model_hero = QFrame()
        model_hero.setObjectName("modelHero")
        hero_layout = QHBoxLayout(model_hero)
        hero_layout.setContentsMargins(20, 17, 20, 17)
        hero_layout.setSpacing(18)

        hero_copy = QVBoxLayout()
        hero_copy.setSpacing(5)
        hero_title = QLabel("Centre de modèles")
        hero_title.setObjectName("modelHeroTitle")
        hero_subtitle = QLabel(
            "Explorez, inspectez et gérez les modèles de Vision Lab "
            "depuis un espace unique."
        )
        hero_subtitle.setObjectName("modelHeroSubtitle")
        hero_subtitle.setWordWrap(True)
        hero_copy.addWidget(hero_title)
        hero_copy.addWidget(hero_subtitle)
        hero_layout.addLayout(hero_copy, 1)

        hero_runtime = QVBoxLayout()
        hero_runtime.setSpacing(4)
        runtime_label = QLabel("PIPELINE D'INFÉRENCE ACTUEL")
        runtime_label.setObjectName("modelHeroRuntimeLabel")
        self.model_center_runtime_value = QLabel("YOLOv8 · ONNX")
        self.model_center_runtime_value.setObjectName("modelHeroRuntimeValue")
        self.model_center_runtime_note = QLabel(
            "Le détecteur de boîtes et le classifieur métier sont deux composants distincts."
        )
        self.model_center_runtime_note.setObjectName("modelHeroRuntimeNote")
        self.model_center_runtime_note.setWordWrap(True)
        hero_runtime.addWidget(runtime_label)
        hero_runtime.addWidget(self.model_center_runtime_value)
        hero_runtime.addWidget(self.model_center_runtime_note)
        hero_layout.addLayout(hero_runtime)
        models_layout.addWidget(model_hero)

        # Panneaux indépendants présentés dans des onglets.
        hardware_card = QGroupBox("Diagnostic de compatibilité")
        hardware_card.setObjectName("modelCenterCard")
        hardware_layout = QVBoxLayout(hardware_card)
        hardware_layout.setSpacing(12)
        hardware_intro = QLabel(
            "Analyse locale et volontaire des ressources de cette machine. "
            "Les résultats estiment les profils adaptés, sans garantir un FPS."
        )
        hardware_intro.setWordWrap(True)
        hardware_layout.addWidget(hardware_intro)
        self.hardware_diagnostic_button = QPushButton("Analyser cette machine")
        self.hardware_diagnostic_button.setObjectName("primary")
        self.hardware_diagnostic_button.clicked.connect(self._run_hardware_diagnostic)
        hardware_layout.addWidget(self.hardware_diagnostic_button)
        self.hardware_summary_text = QTextEdit()
        self.hardware_summary_text.setObjectName("hardwareSummary")
        self.hardware_summary_text.setReadOnly(True)
        self.hardware_summary_text.setMinimumHeight(165)
        self.hardware_summary_text.setPlaceholderText(
            "Aucun diagnostic effectué. L'analyse démarre uniquement à votre demande."
        )
        hardware_layout.addWidget(self.hardware_summary_text, 1)

        release_card = QGroupBox("Publications du projet Vision Lab")
        release_card.setObjectName("modelCenterCard")
        release_layout = QVBoxLayout(release_card)
        release_layout.setSpacing(12)
        release_intro = QLabel(
            "Fichiers réellement publiés dans les Releases GitHub du projet. "
            "Les poids absents des publications ne sont pas proposés au téléchargement."
        )
        release_intro.setWordWrap(True)
        release_layout.addWidget(release_intro)
        self.refresh_releases_button = QPushButton("Actualiser les publications")
        self.refresh_releases_button.setProperty("class", "controlButton")
        self.refresh_releases_button.clicked.connect(self._refresh_release_catalog)
        release_layout.addWidget(self.refresh_releases_button)
        self.release_catalog_text = QTextEdit()
        self.release_catalog_text.setObjectName("releaseCatalog")
        self.release_catalog_text.setReadOnly(True)
        self.release_catalog_text.setMinimumHeight(165)
        self.release_catalog_text.setPlaceholderText(
            "Cliquez sur Actualiser pour consulter les Releases publiques."
        )
        release_layout.addWidget(self.release_catalog_text, 1)

        local_page = QWidget()
        local_layout = QVBoxLayout(local_page)
        local_layout.setContentsMargins(0, 0, 0, 0)
        local_layout.setSpacing(12)

        models_body = QSplitter(Qt.Horizontal)
        models_body.setChildrenCollapsible(False)
        models_body.setHandleWidth(6)

        local_left_panel = QWidget()
        local_left_panel.setMaximumWidth(320)
        local_left_layout = QVBoxLayout(local_left_panel)
        local_left_layout.setContentsMargins(0, 0, 0, 0)
        local_left_layout.setSpacing(8)
        self.model_search_edit = QLineEdit()
        self.model_search_edit.setObjectName("modelSearch")
        self.model_search_edit.setPlaceholderText("Rechercher un modèle local…")
        self.model_search_edit.textChanged.connect(self._filter_model_entries)
        local_left_layout.addWidget(self.model_search_edit)
        self.model_status_filter = QComboBox()
        self.model_status_filter.addItems([
            "Tous les états", "Installé", "Absent", "Incomplet", "Erreur"
        ])
        self.model_status_filter.currentTextChanged.connect(self._filter_model_entries)
        local_left_layout.addWidget(self.model_status_filter)

        self.model_library_count_label = QLabel("Registre local")
        self.model_library_count_label.setObjectName("modelLibraryCount")
        local_left_layout.addWidget(self.model_library_count_label)

        self.model_library_empty_label = QLabel(
            "Les modèles déclarés dans le registre apparaîtront ici."
        )
        self.model_library_empty_label.setObjectName("modelEmptyState")
        self.model_library_empty_label.setWordWrap(True)
        self.model_library_empty_label.setAlignment(Qt.AlignCenter)
        self.model_library_empty_label.hide()
        local_left_layout.addWidget(self.model_library_empty_label)

        self.model_list = QListWidget()
        self.model_list.setMinimumWidth(180)
        self.model_list.setMaximumWidth(280)
        self.model_list.setObjectName("modelList")
        self.model_list.setToolTip(
            "Sélectionnez un modèle pour consulter ses informations."
        )
        local_left_layout.addWidget(self.model_list, 1)
        models_body.addWidget(local_left_panel)

        details_panel = QWidget()
        details_layout = QVBoxLayout(details_panel)
        details_layout.setContentsMargins(0, 0, 0, 0)
        details_layout.setSpacing(8)

        self.model_name_label = QLabel("Aucun modèle sélectionné")
        self.model_name_label.setObjectName("section")
        self.model_name_label.setWordWrap(True)
        details_layout.addWidget(self.model_name_label)

        self.model_status_label = QLabel(
            "Actualisez le catalogue pour afficher les modèles."
        )
        self.model_status_label.setWordWrap(True)
        details_layout.addWidget(self.model_status_label)

        self.model_details_text = QTextEdit()
        self.model_details_text.setReadOnly(True)
        self.model_details_text.setObjectName('modelDetails')
        self.model_details_text.setMinimumHeight(160)
        self.model_details_text.setMinimumWidth(220)
        self.model_details_text.setPlaceholderText(
            "Les informations du modèle apparaîtront ici."
        )
        details_layout.addWidget(self.model_details_text, 1)

        models_body.addWidget(details_panel)
        models_body.setStretchFactor(0, 0)
        models_body.setStretchFactor(1, 1)
        models_body.setSizes([245, 650])
        local_layout.addWidget(models_body, 1)

        model_actions = QHBoxLayout()

        self.refresh_models_button = QPushButton("Actualiser")
        self.refresh_models_button.setProperty("class", "controlButton")
        model_actions.addWidget(self.refresh_models_button)

        self.validate_model_button = QPushButton("Vérifier")
        self.validate_model_button.setProperty("class", "controlButton")
        model_actions.addWidget(self.validate_model_button)

        self.install_model_button = QPushButton("Installer")
        self.install_model_button.setObjectName("primary")
        model_actions.addWidget(self.install_model_button)

        self.cancel_install_button = QPushButton("Annuler")
        self.cancel_install_button.setProperty("class", "controlButton")
        self.cancel_install_button.setEnabled(False)
        model_actions.addWidget(self.cancel_install_button)

        local_layout.addLayout(model_actions)

        self.model_progress_bar = QProgressBar()
        self.model_progress_bar.setRange(0, 100)
        self.model_progress_bar.setValue(0)
        self.model_progress_bar.setTextVisible(True)
        self.model_progress_bar.hide()
        local_layout.addWidget(self.model_progress_bar)

        self.model_progress_label = QLabel(
            "Aucune opération en cours."
        )
        self.model_progress_label.setWordWrap(True)
        self.model_progress_label.setObjectName("muted")
        local_layout.addWidget(self.model_progress_label)

        # Catalogue externe actualisé depuis l'index officiel Ultralytics.
        external_page = QWidget()
        external_layout = QVBoxLayout(external_page)
        external_layout.setContentsMargins(0, 0, 0, 0)
        external_layout.setSpacing(12)
        external_toolbar = QHBoxLayout()
        self.ultralytics_search_edit = QLineEdit()
        self.ultralytics_search_edit.setObjectName("modelSearch")
        self.ultralytics_search_edit.setPlaceholderText(
            "Rechercher une famille, une tâche ou un modèle…"
        )
        self.ultralytics_search_edit.textChanged.connect(self._filter_ultralytics_catalog)
        external_toolbar.addWidget(self.ultralytics_search_edit, 1)
        self.ultralytics_task_filter = QComboBox()
        self.ultralytics_task_filter.addItems([
            "Toutes les tâches", "Détection", "Classification",
            "Segmentation", "Pose", "Profondeur", "OBB",
        ])
        self.ultralytics_task_filter.currentTextChanged.connect(
            self._filter_ultralytics_catalog
        )
        external_toolbar.addWidget(self.ultralytics_task_filter)
        self.ultralytics_refresh_button = QPushButton("Actualiser le catalogue")
        self.ultralytics_refresh_button.setObjectName("primary")
        self.ultralytics_refresh_button.clicked.connect(self._refresh_ultralytics_catalog)
        external_toolbar.addWidget(self.ultralytics_refresh_button)
        external_layout.addLayout(external_toolbar)

        self.ultralytics_catalog_status = QLabel(
            "Le catalogue officiel sera consulté à l'ouverture de cet onglet."
        )
        self.ultralytics_catalog_status.setObjectName("modelCenterStatus")
        self.ultralytics_catalog_status.setWordWrap(True)
        external_layout.addWidget(self.ultralytics_catalog_status)

        self.ultralytics_empty_label = QLabel(
            "Aucune architecture ne correspond aux critères sélectionnés."
        )
        self.ultralytics_empty_label.setObjectName("modelEmptyState")
        self.ultralytics_empty_label.setWordWrap(True)
        self.ultralytics_empty_label.setAlignment(Qt.AlignCenter)
        self.ultralytics_empty_label.hide()
        external_layout.addWidget(self.ultralytics_empty_label)

        self.ultralytics_table = QTableWidget(0, 4)
        self.ultralytics_table.setHorizontalHeaderLabels([
            "Architecture", "Tâches", "Disponibilité", "Vision Lab",
        ])
        self.ultralytics_table.setAlternatingRowColors(True)
        self.ultralytics_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.ultralytics_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.ultralytics_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.ultralytics_table.verticalHeader().setVisible(False)
        header = self.ultralytics_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.ultralytics_table.setMinimumHeight(185)
        self.ultralytics_table.itemSelectionChanged.connect(
            self._show_external_model_details
        )
        self.ultralytics_details = QTextBrowser()
        self.ultralytics_details.setOpenExternalLinks(True)
        self.ultralytics_details.setReadOnly(True)
        self.ultralytics_details.setMinimumHeight(100)
        self.ultralytics_details.setPlaceholderText(
            "Sélectionnez une architecture pour consulter ses tâches, sa disponibilité "
            "et les conditions d'intégration."
        )

        catalog_splitter = QSplitter(Qt.Vertical)
        catalog_splitter.setChildrenCollapsible(False)
        catalog_splitter.setHandleWidth(6)
        catalog_splitter.addWidget(self.ultralytics_table)
        catalog_splitter.addWidget(self.ultralytics_details)
        catalog_splitter.setStretchFactor(0, 3)
        catalog_splitter.setStretchFactor(1, 1)
        catalog_splitter.setSizes([360, 130])
        external_layout.addWidget(catalog_splitter, 1)

        external_actions = QVBoxLayout()
        external_actions.setSpacing(7)

        detector_action_row = QHBoxLayout()
        self.ultralytics_checkpoint_combo = QComboBox()
        self.ultralytics_checkpoint_combo.setMinimumWidth(155)
        self.ultralytics_checkpoint_combo.setToolTip(
            "Variante officielle des poids de détection à télécharger."
        )
        self.ultralytics_checkpoint_combo.currentTextChanged.connect(
            self._sync_ultralytics_detector_controls
        )
        detector_action_row.addWidget(self.ultralytics_checkpoint_combo, 1)

        self.ultralytics_download_button = QPushButton("Télécharger et préparer")
        self.ultralytics_download_button.setObjectName("primary")
        self.ultralytics_download_button.setEnabled(False)
        detector_action_row.addWidget(self.ultralytics_download_button)

        self.ultralytics_cancel_button = QPushButton("Annuler")
        self.ultralytics_cancel_button.setEnabled(False)
        detector_action_row.addWidget(self.ultralytics_cancel_button)

        self.ultralytics_activate_button = QPushButton("Activer dans Vision Lab")
        self.ultralytics_activate_button.setEnabled(False)
        detector_action_row.addWidget(self.ultralytics_activate_button)
        external_actions.addLayout(detector_action_row)

        self.ultralytics_prepare_progress = QProgressBar()
        self.ultralytics_prepare_progress.setRange(0, 100)
        self.ultralytics_prepare_progress.setValue(0)
        self.ultralytics_prepare_progress.setTextVisible(False)
        self.ultralytics_prepare_progress.hide()
        external_actions.addWidget(self.ultralytics_prepare_progress)

        self.ultralytics_prepare_status = QLabel(
            "Sélectionnez un checkpoint de détection pour le télécharger et le préparer."
        )
        self.ultralytics_prepare_status.setObjectName("muted")
        self.ultralytics_prepare_status.setWordWrap(True)
        external_actions.addWidget(self.ultralytics_prepare_status)

        candidate_row = QHBoxLayout()
        self.ultralytics_candidate_button = QPushButton("Retenir comme candidat à évaluer")
        self.ultralytics_candidate_button.setEnabled(False)
        self.ultralytics_candidate_button.clicked.connect(self._select_external_candidate)
        candidate_row.addWidget(self.ultralytics_candidate_button)
        saved_candidate = self.selected_external_model
        saved_label = (
            f"Candidat enregistré : {saved_candidate}"
            if saved_candidate else "Aucun candidat sélectionné."
        )
        self.ultralytics_candidate_label = QLabel(saved_label)
        self.ultralytics_candidate_label.setObjectName("muted")
        candidate_row.addWidget(self.ultralytics_candidate_label, 1)
        external_actions.addLayout(candidate_row)
        external_layout.addLayout(external_actions)

        # Vue d'ensemble : indicateurs reliés aux états réellement connus.
        overview_page = QWidget()
        overview_layout = QVBoxLayout(overview_page)
        overview_layout.setContentsMargins(4, 4, 4, 4)
        overview_layout.setSpacing(14)

        def create_metric_card(title, value, caption):
            card = QFrame()
            card.setObjectName("modelMetricCard")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(15, 13, 15, 13)
            card_layout.setSpacing(5)

            title_label = QLabel(title.upper())
            title_label.setObjectName("modelMetricTitle")
            value_label = QLabel(value)
            value_label.setObjectName("modelMetricValue")
            caption_label = QLabel(caption)
            caption_label.setObjectName("modelMetricCaption")
            caption_label.setWordWrap(True)

            card_layout.addWidget(title_label)
            card_layout.addWidget(value_label)
            card_layout.addWidget(caption_label)
            return card, value_label, caption_label

        metrics_row = QHBoxLayout()
        metrics_row.setSpacing(10)

        local_metric, self.overview_local_count, self.overview_local_caption = (
            create_metric_card(
                "Registre local",
                "0",
                "Modèles déclarés dans la bibliothèque de Vision Lab.",
            )
        )
        installed_metric, self.overview_installed_count, self.overview_installed_caption = (
            create_metric_card(
                "Installés",
                "0",
                "Modèles dont les fichiers sont présents et reconnus.",
            )
        )
        candidate_metric, self.overview_candidate_value, self.overview_candidate_caption = (
            create_metric_card(
                "Candidat externe",
                "Aucun",
                "Aucun candidat retenu pour évaluation.",
            )
        )

        metrics_row.addWidget(local_metric, 1)
        metrics_row.addWidget(installed_metric, 1)
        metrics_row.addWidget(candidate_metric, 1)
        overview_layout.addLayout(metrics_row)

        quick_actions_card = QFrame()
        quick_actions_card.setObjectName("modelOverviewCard")
        quick_actions_layout = QVBoxLayout(quick_actions_card)
        quick_actions_layout.setContentsMargins(16, 12, 16, 12)
        quick_actions_layout.setSpacing(9)
        quick_actions_title = QLabel("Accès direct")
        quick_actions_title.setObjectName("modelOverviewTitle")
        quick_actions_layout.addWidget(quick_actions_title)

        quick_actions_row = QHBoxLayout()
        quick_actions_row.setSpacing(8)
        quick_actions = (
            ("Bibliothèque locale", 1, "Consulter les modèles et leurs fichiers locaux"),
            ("Explorer le catalogue", 2, "Rechercher une architecture officielle"),
            ("Compatibilité matérielle", 3, "Analyser cette machine après consentement"),
            ("Releases du projet", 4, "Consulter les fichiers réellement publiés"),
        )
        for label, page_index, tooltip in quick_actions:
            action_button = QPushButton(label)
            action_button.setObjectName("modelQuickActionButton")
            action_button.setMinimumHeight(42)
            action_button.setToolTip(tooltip)
            action_button.clicked.connect(
                lambda _checked=False, target=page_index:
                    self.model_center_tabs.setCurrentIndex(target)
            )
            quick_actions_row.addWidget(action_button, 1)
        quick_actions_layout.addLayout(quick_actions_row)
        overview_layout.addWidget(quick_actions_card)

        validation_card = QFrame()
        validation_card.setObjectName("modelOverviewCard")
        validation_layout = QVBoxLayout(validation_card)
        validation_layout.setContentsMargins(16, 14, 16, 14)
        validation_layout.setSpacing(10)

        validation_title = QLabel("Cycle de validation avant activation")
        validation_title.setObjectName("modelOverviewTitle")
        validation_description = QLabel(
            "Un modèle repéré dans un catalogue n'est pas automatiquement compatible. "
            "Vision Lab doit vérifier ses poids, son format, son pré/post-traitement "
            "et son comportement sur des séquences réelles."
        )
        validation_description.setObjectName("modelMetricCaption")
        validation_description.setWordWrap(True)
        validation_layout.addWidget(validation_title)
        validation_layout.addWidget(validation_description)

        validation_steps = QHBoxLayout()
        validation_steps.setSpacing(8)
        for step_text in (
            "01 · Poids vérifiés",
            "02 · Format validé",
            "03 · Pipeline adapté",
            "04 · Tests comparatifs",
        ):
            step_label = QLabel(step_text)
            step_label.setObjectName("modelValidationStep")
            step_label.setWordWrap(True)
            validation_steps.addWidget(step_label, 1)
        validation_layout.addLayout(validation_steps)
        overview_layout.addWidget(validation_card)

        source_card = QFrame()
        source_card.setObjectName("modelOverviewCard")
        source_layout = QVBoxLayout(source_card)
        source_layout.setContentsMargins(16, 14, 16, 14)
        source_layout.setSpacing(9)
        source_title = QLabel("État des espaces")
        source_title.setObjectName("modelOverviewTitle")
        source_layout.addWidget(source_title)

        source_rows = QVBoxLayout()
        source_rows.setSpacing(7)

        def add_source_row(name, initial_state):
            row = QHBoxLayout()
            name_label = QLabel(name)
            name_label.setObjectName("modelSourceName")
            state_label = QLabel(initial_state)
            state_label.setObjectName("modelSourceState")
            row.addWidget(name_label)
            row.addStretch()
            row.addWidget(state_label)
            source_rows.addLayout(row)
            return state_label

        self.overview_external_state = add_source_row(
            "Catalogue Ultralytics",
            self._ultralytics_catalog_state,
        )
        self.overview_hardware_state = add_source_row(
            "Compatibilité de cette machine",
            self._hardware_diagnostic_status,
        )
        self.overview_releases_state = add_source_row(
            "Publications Vision Lab",
            self._release_catalog_status,
        )
        source_layout.addLayout(source_rows)
        overview_layout.addWidget(source_card)
        overview_layout.addStretch()

        # Le QTabWidget reste le conteneur des pages : le contrôleur conserve
        # ainsi ses points d'accès et ses signaux existants. La navigation
        # visuelle dédiée reste compacte et horizontale dans cette page.
        self.model_center_tabs = QTabWidget()
        self.model_center_tabs.tabBar().hide()
        self.model_center_tabs.addTab(overview_page, "Vue d'ensemble")
        self.model_center_tabs.addTab(local_page, "Bibliothèque locale")
        self.model_center_tabs.addTab(external_page, "Catalogue Ultralytics")
        self.model_center_tabs.addTab(hardware_card, "Compatibilité matérielle")
        self.model_center_tabs.addTab(release_card, "Releases Vision Lab")
        self.model_center_tabs.currentChanged.connect(self._on_model_center_tab_changed)

        workspace = QWidget()
        workspace_layout = QVBoxLayout(workspace)
        workspace_layout.setContentsMargins(0, 0, 0, 0)
        workspace_layout.setSpacing(8)

        navigation_panel = QFrame()
        navigation_panel.setObjectName("modelWorkspaceNav")
        navigation_layout = QHBoxLayout(navigation_panel)
        navigation_layout.setContentsMargins(7, 7, 7, 7)
        navigation_layout.setSpacing(5)

        self.model_center_nav_buttons = []
        navigation_items = (
            ("Aperçu", "Vue d'ensemble et état général"),
            ("Bibliothèque", "Modèles déclarés et fichiers locaux"),
            ("Catalogue", "Architectures du catalogue officiel"),
            ("Matériel", "Compatibilité de cette machine"),
            ("Releases", "Publications vérifiées de Vision Lab"),
        )
        for index, (label, tooltip) in enumerate(navigation_items):
            nav_button = QPushButton(label)
            nav_button.setObjectName("modelNavButton")
            nav_button.setCheckable(True)
            nav_button.setToolTip(tooltip)
            nav_button.setMinimumHeight(37)
            nav_button.clicked.connect(
                lambda _checked=False, page_index=index:
                    self.model_center_tabs.setCurrentIndex(page_index)
            )
            self.model_center_nav_buttons.append(nav_button)
            navigation_layout.addWidget(nav_button, 1)

        workspace_layout.addWidget(navigation_panel)
        workspace_layout.addWidget(self.model_center_tabs, 1)
        models_layout.addWidget(workspace, 1)

        self.model_center_tabs.currentChanged.connect(
            self._sync_model_center_navigation
        )
        self._sync_model_center_navigation(0)
        self._update_model_center_overview()

        self._ultralytics_refresh_timer = QTimer(self)
        self._ultralytics_refresh_timer.setInterval(6 * 60 * 60 * 1000)
        self._ultralytics_refresh_timer.timeout.connect(self._refresh_ultralytics_catalog)

        # ================================================================
        # Pages et navigation
        # ================================================================
        self._arrange_pages(
            layout,
            (
                (
                    general_group,
                    "Général",
                    "Mode d’analyse, apparence et auteur des rapports",
                ),
                (
                    save_group,
                    "Sauvegarde",
                    "Images de prédiction et dossier de sortie",
                ),
                (
                    analysis_group,
                    "Analyse",
                    "Intervalle de traitement et seuils de décision",
                ),
                (
                    buffer_group,
                    "Pré-traitement",
                    "Mise en mémoire des images avant lecture",
                ),
                (
                    advanced_group,
                    "Matériel",
                    "Accélération de l’inférence et surveillance",
                ),
                (
                    models_group,
                    "Modèles",
                    "Catalogue, validation et installation des modèles",
                ),
            ),
        )

        # ================================================================
        # Boutons OK / Annuler
        # ================================================================
        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel
        )

        buttons.button(QDialogButtonBox.Ok).setText("Enregistrer")
        buttons.button(QDialogButtonBox.Ok).setObjectName("primary")
        buttons.button(QDialogButtonBox.Cancel).setText("Annuler")

        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout.addWidget(buttons)

        self._init_values(parent)
        self._update_model_center_overview()
        if parent is not None and hasattr(parent, "model_manager"):
            self.update_active_detector_display(parent.model_manager)

    # ------------------------------------------------------------------
    # Model Center : catalogue officiel, filtres et veille continue
    # ------------------------------------------------------------------
    def _sync_model_center_navigation(self, index):
        for button_index, button in enumerate(self.model_center_nav_buttons):
            button.setChecked(button_index == index)

    def _update_model_center_overview(self):
        entries = list(self._all_model_entries)
        installed = sum(
            1 for entry in entries
            if entry.get("display_status") == "Installé"
        )
        self.overview_local_count.setText(str(len(entries)))
        self.overview_local_caption.setText(
            f"{installed} installé(s) · {max(0, len(entries) - installed)} autre(s)"
        )
        self.overview_installed_count.setText(str(installed))
        self.overview_installed_caption.setText(
            "Fichiers locaux reconnus par le registre."
            if installed
            else "Aucun modèle installé confirmé."
        )

        candidate = self.selected_external_model
        if isinstance(candidate, dict):
            candidate_name = candidate.get("name") or candidate.get("id") or "Retenu"
        else:
            candidate_name = str(candidate) if candidate else "Aucun"
        self.overview_candidate_value.setText(candidate_name)
        self.overview_candidate_caption.setText(
            "Candidat d'évaluation · non activé"
            if candidate
            else "Aucun candidat retenu pour évaluation."
        )

        self.overview_external_state.setText(self._ultralytics_catalog_state)
        self.overview_hardware_state.setText(self._hardware_diagnostic_status)
        self.overview_releases_state.setText(self._release_catalog_status)

    def _on_model_center_tab_changed(self, index):
        is_catalog_page = (
            self.model_center_tabs.tabText(index) == "Catalogue Ultralytics"
        )
        if is_catalog_page:
            if self._ultralytics_last_refresh is None:
                self._refresh_ultralytics_catalog()
            if not self._ultralytics_refresh_timer.isActive():
                self._ultralytics_refresh_timer.start()
        else:
            self._ultralytics_refresh_timer.stop()

    def showEvent(self, event):
        """Réactive l'actualisation uniquement si le catalogue est visible."""

        super().showEvent(event)
        if (
            self.model_center_tabs.currentIndex() == 2
            and not self._ultralytics_refresh_timer.isActive()
        ):
            if self._ultralytics_last_refresh is None:
                self._refresh_ultralytics_catalog()
            self._ultralytics_refresh_timer.start()

    def hideEvent(self, event):
        """Suspend les actualisations lorsque la fenêtre Paramètres est masquée."""

        self._ultralytics_refresh_timer.stop()
        super().hideEvent(event)

    def _filter_model_entries(self, *_args):
        """Filtre le registre local et présente un état vide explicite."""

        query = self.model_search_edit.text().strip().lower()
        status_filter = self.model_status_filter.currentText()
        self.model_list.clear()
        self._model_items.clear()

        for entry in self._all_model_entries:
            model_id = entry.get("id") or entry.get("model_id")
            name = entry.get("name") or model_id or ""
            status = entry.get("display_status", "")
            haystack = (
                f"{name} {model_id} {entry.get('description', '')}"
            ).lower()

            if query and query not in haystack:
                continue
            if status_filter != "Tous les états" and status != status_filter:
                continue

            item = QListWidgetItem(
                f"{name}  ·  {status}" if status else str(name)
            )
            item.setData(Qt.UserRole, model_id)
            item.setToolTip(entry.get("description", ""))
            self.model_list.addItem(item)
            self._model_items[model_id] = item

        total_count = len(self._all_model_entries)
        visible_count = self.model_list.count()
        self.model_library_count_label.setText(
            f"{visible_count} affiché(s) sur {total_count} modèle(s)"
        )

        if visible_count:
            self.model_library_empty_label.hide()
            self.model_list.setCurrentRow(0)
        else:
            self.model_library_empty_label.show()
            if total_count == 0:
                self.model_library_empty_label.setText(
                    "Aucun modèle n'est déclaré dans le registre local. "
                    "Actualisez la bibliothèque ou vérifiez le registre du projet."
                )
                self.model_name_label.setText("Bibliothèque vide")
                self.model_status_label.setText(
                    "Aucun modèle disponible dans le registre local."
                )
            else:
                self.model_library_empty_label.setText(
                    "Aucun modèle ne correspond à la recherche et aux filtres. "
                    "Modifiez les critères pour afficher des résultats."
                )
                self.model_name_label.setText("Aucun résultat")
                self.model_status_label.setText(
                    "Ajustez la recherche ou sélectionnez un autre état."
                )
            self.model_details_text.clear()

        self._update_model_center_overview()

    def _refresh_ultralytics_catalog(self):
        worker = self._ultralytics_worker
        if worker is not None and worker.isRunning():
            return
        self.ultralytics_refresh_button.setEnabled(False)
        self.ultralytics_refresh_button.setText("Mise à jour…")
        self.ultralytics_catalog_status.setText(
            "Consultation de la documentation officielle Ultralytics…"
        )
        self._ultralytics_catalog_state = "Actualisation…"
        self._update_model_center_overview()
        self._ultralytics_worker = _UltralyticsCatalogWorker(self)
        self._ultralytics_worker.completed.connect(self._on_ultralytics_catalog_loaded)
        self._ultralytics_worker.finished.connect(self._ultralytics_worker.deleteLater)
        self._ultralytics_worker.start()

    def _on_ultralytics_catalog_loaded(self, payload):
        self.ultralytics_refresh_button.setEnabled(True)
        self.ultralytics_refresh_button.setText("Actualiser le catalogue")
        self._ultralytics_worker = None
        if not payload.get("success"):
            self.ultralytics_catalog_status.setText(
                "Actualisation impossible ; les dernières données affichées sont conservées. "
                + payload.get("error", "")
            )
            self._ultralytics_catalog_state = "Indisponible"
            self._update_model_center_overview()
            return
        data = payload.get("data", {})
        self._ultralytics_models = data.get("models", [])
        self._ultralytics_last_refresh = data.get("fetched_at")
        self._filter_ultralytics_catalog()
        self.ultralytics_catalog_status.setText(
            f"{len(self._ultralytics_models)} familles et architectures lues depuis "
            "la documentation officielle. Actualisation automatique toutes les 6 heures "
            "tant que ce catalogue est visible."
        )
        self._ultralytics_catalog_state = (
            f"{len(self._ultralytics_models)} architectures consultées"
        )
        self._update_model_center_overview()

    def _filter_ultralytics_catalog(self, *_args):
        query = self.ultralytics_search_edit.text().strip().lower()
        task_filter = self.ultralytics_task_filter.currentText()
        task_map = {
            "Détection": ("detect", "detection"),
            "Classification": ("classify", "classification"),
            "Segmentation": ("segment", "segmentation"),
            "Pose": ("pose", "keypoint"),
            "Profondeur": ("depth",),
            "OBB": ("obb", "oriented"),
        }
        selected = []
        for model in self._ultralytics_models:
            tasks = model.get("tasks", [])
            haystack = " ".join([
                model.get("name", ""),
                model.get("use_case", ""),
                " ".join(tasks),
                " ".join(model.get("modes", [])),
            ]).lower()
            if query and query not in haystack:
                continue
            if task_filter != "Toutes les tâches":
                accepted = task_map.get(task_filter, ())
                if not any(token in " ".join(tasks).lower() for token in accepted):
                    continue
            selected.append(model)

        self.ultralytics_table.setRowCount(len(selected))
        for row, model in enumerate(selected):
            tasks_text = ", ".join(model.get("tasks", [])) or "Non renseigné"
            availability = {
                "released": "Publié",
                "preview": "À venir / aperçu",
                "limited": "Prise en charge limitée",
                "export_only": "Export uniquement",
                "reference": "Référence",
            }.get(model.get("availability"), "À vérifier")
            vision_status = (
                "Candidat — non intégré"
                if model.get("availability") in {"released", "limited", "export_only"}
                else "Veille — poids indisponibles"
            )
            for column, value in enumerate((
                model.get("name", ""), tasks_text, availability, vision_status
            )):
                item = QTableWidgetItem(value)
                item.setData(Qt.UserRole, model.get("id"))
                self.ultralytics_table.setItem(row, column, item)
            self.ultralytics_table.setRowHeight(row, 34)

        if selected:
            self.ultralytics_empty_label.hide()
            self.ultralytics_table.selectRow(0)
        else:
            self.ultralytics_details.clear()
            self.ultralytics_candidate_button.setEnabled(False)
            if self._ultralytics_last_refresh is not None:
                if self._ultralytics_models:
                    message = (
                        "Aucune architecture ne correspond à la recherche ou à la tâche "
                        "sélectionnée. Modifiez les filtres pour retrouver des résultats."
                    )
                else:
                    message = (
                        "La consultation du catalogue n'a retourné aucune architecture."
                    )
                self.ultralytics_empty_label.setText(message)
                self.ultralytics_empty_label.show()
            else:
                self.ultralytics_empty_label.hide()

    def _selected_external_model(self):
        row = self.ultralytics_table.currentRow()
        if row < 0 or self.ultralytics_table.item(row, 0) is None:
            return None
        model_id = self.ultralytics_table.item(row, 0).data(Qt.UserRole)
        return next(
            (item for item in self._ultralytics_models if item.get("id") == model_id),
            None,
        )

    def _show_external_model_details(self):
        model = self._selected_external_model()
        if not model:
            self.ultralytics_candidate_button.setEnabled(False)
            self.ultralytics_checkpoint_combo.clear()
            self._sync_ultralytics_detector_controls()
            return
        tasks = ", ".join(model.get("tasks", [])) or "Non renseigné"
        modes = ", ".join(model.get("modes", [])) or "Non renseigné"
        checkpoints = ", ".join(model.get("detection_checkpoints", []))
        if not checkpoints:
            checkpoints = "Non répertoriés dans l'index général"
        safe = html.escape
        text = (
            f"<h3>{safe(model.get('name', 'Modèle'))}</h3>"
            f"<p>{safe(model.get('use_case', ''))}</p>"
            f"<p><b>Tâches :</b> {safe(tasks)}"
            f" &nbsp; <b>Modes :</b> {safe(modes)}</p>"
            f"<p><b>Exemples de poids de détection :</b> {safe(checkpoints)}</p>"
            f"<p><b>Licence :</b> {safe(model.get('license_note', 'À vérifier'))}</p>"
            f"<p><b>Disponibilité :</b> {safe(model.get('availability_note', 'Non renseignée'))}</p>"
            "<p><b>Vision Lab :</b> compatibilité non validée. Le format des poids, "
            "le prétraitement, le post-traitement et les performances doivent être "
            "testés avant toute activation.</p>"
            f"<p><a href='{safe(model.get('official_url', 'https://docs.ultralytics.com/models'))}'>"
            "Consulter la documentation officielle</a></p>"
        )
        self.ultralytics_details.setHtml(text)

        available_checkpoints = model.get("detection_checkpoints", [])
        self.ultralytics_checkpoint_combo.blockSignals(True)
        self.ultralytics_checkpoint_combo.clear()
        for checkpoint in available_checkpoints:
            self.ultralytics_checkpoint_combo.addItem(checkpoint, checkpoint)
        self.ultralytics_checkpoint_combo.blockSignals(False)

        self.ultralytics_candidate_button.setEnabled(
            model.get("availability") in {"released", "limited", "export_only"}
        )
        self._sync_ultralytics_detector_controls()

    def selected_external_checkpoint(self):
        """Retourne le checkpoint de détection sélectionné dans le catalogue."""
        value = self.ultralytics_checkpoint_combo.currentData()
        return str(value or self.ultralytics_checkpoint_combo.currentText() or "").strip()

    def _find_prepared_detector_path(self, checkpoint):
        if not checkpoint:
            return None

        cached = self._prepared_detector_paths.get(checkpoint)
        if cached and Path(cached).is_file():
            return str(Path(cached).resolve())

        owner = self.parent()
        manager = getattr(owner, "model_manager", None)
        user_models_dir = getattr(manager, "user_models_dir", None)
        if user_models_dir is None:
            return None

        stem = Path(checkpoint).stem
        candidate = (
            Path(user_models_dir)
            / "ultralytics"
            / stem
            / f"{stem}.onnx"
        ).resolve()
        if candidate.is_file():
            self._prepared_detector_paths[checkpoint] = str(candidate)
            return str(candidate)
        return None

    def prepared_detector_path(self, checkpoint=None):
        """Chemin ONNX préparé pour le checkpoint sélectionné, s'il existe."""
        checkpoint = checkpoint or self.selected_external_checkpoint()
        return self._find_prepared_detector_path(checkpoint)

    def _sync_ultralytics_detector_controls(self, *_args):
        checkpoint = self.selected_external_checkpoint()
        busy = self._ultralytics_prepare_busy
        self.ultralytics_download_button.setEnabled(bool(checkpoint) and not busy)
        prepared = self._find_prepared_detector_path(checkpoint)
        self.ultralytics_activate_button.setEnabled(
            bool(prepared) and not busy
        )

    def set_ultralytics_prepare_busy(self, busy):
        self._ultralytics_prepare_busy = bool(busy)
        self.ultralytics_checkpoint_combo.setEnabled(not busy)
        self.ultralytics_download_button.setEnabled(
            not busy and bool(self.selected_external_checkpoint())
        )
        self.ultralytics_cancel_button.setEnabled(busy)
        self.ultralytics_activate_button.setEnabled(
            not busy and bool(self.prepared_detector_path())
        )

    def set_ultralytics_prepare_progress(self, message, percent=None):
        self.ultralytics_prepare_status.setText(str(message))
        self.ultralytics_prepare_progress.show()
        if percent is None:
            self.ultralytics_prepare_progress.setRange(0, 0)
        else:
            self.ultralytics_prepare_progress.setRange(0, 100)
            self.ultralytics_prepare_progress.setValue(
                max(0, min(100, int(percent)))
            )

    def set_prepared_detector(self, checkpoint, onnx_path):
        path = Path(onnx_path).expanduser().resolve()
        if not path.is_file() or path.suffix.lower() != ".onnx":
            raise ValueError("Le détecteur préparé doit être un fichier ONNX existant.")
        self._prepared_detector_paths[str(checkpoint)] = str(path)
        if self.selected_external_checkpoint() == str(checkpoint):
            self.set_ultralytics_prepare_progress(
                f"{checkpoint} est prêt. Il n'est pas encore activé.",
                100,
            )
        self._sync_ultralytics_detector_controls()

    def update_active_detector_display(self, model_manager):
        name_getter = getattr(model_manager, "get_active_detector_name", None)
        if callable(name_getter):
            name = name_getter()
        else:
            name = "Détecteur non déterminé"
        self.model_center_runtime_value.setText(f"{name} · ONNX")

        relative_getter = getattr(
            model_manager,
            "get_active_detector_relative_path",
            None,
        )
        relative = relative_getter() if callable(relative_getter) else ""
        if relative:
            self.model_center_runtime_note.setText(
                "Détecteur utilisateur actif. Les poids téléchargés restent génériques "
                "tant qu'ils ne sont pas réentraînés sur vos données."
            )
        else:
            self.model_center_runtime_note.setText(
                "Détecteur fourni par l'installation. La classification métier reste distincte."
            )

    def _select_external_candidate(self):
        model = self._selected_external_model()
        if not model:
            return
        self.selected_external_model = model
        self.ultralytics_candidate_label.setText(
            f"Candidat retenu : {model.get('name')} — à exporter et évaluer avant utilisation."
        )
        self._update_model_center_overview()
        QMessageBox.information(
            self,
            "Candidat enregistré",
            f"{model.get('name')} est retenu dans cette session comme candidat à évaluer. "
            "Le détecteur actif n'est pas modifié : l'intégration nécessite un export "
            "et une validation spécifiques à Vision Lab.",
        )

    # ------------------------------------------------------------------
    # Model Center : diagnostic matériel et Releases
    # ------------------------------------------------------------------
    def _run_hardware_diagnostic(self):
        """Lance le diagnostic après consentement, sans bloquer l'interface."""

        if (
            self._hardware_worker is not None
            and self._hardware_worker.isRunning()
        ):
            return

        answer = QMessageBox.question(
            self,
            "Autoriser le diagnostic matériel",
            "Le diagnostic interroge localement le CPU, la RAM, le GPU, CUDA, "
            "ONNX Runtime et le disque. Aucune donnée matérielle ne sera envoyée. "
            "Lancer l'analyse ?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return

        self.hardware_diagnostic_button.setEnabled(False)
        self.hardware_diagnostic_button.setText("Analyse en cours…")
        self.hardware_summary_text.setPlainText(
            "Collecte des informations matérielles…\n"
            "Cette opération s'exécute en arrière-plan."
        )
        self._hardware_diagnostic_status = "Analyse en cours…"
        self._update_model_center_overview()

        self._hardware_worker = _HardwareDiagnosticWorker(self)
        self._hardware_worker.completed.connect(
            self._on_hardware_diagnostic_loaded
        )
        self._hardware_worker.finished.connect(
            self._on_hardware_diagnostic_worker_finished
        )
        self._hardware_worker.finished.connect(
            self._hardware_worker.deleteLater
        )
        self._hardware_worker.start()

    def _on_hardware_diagnostic_loaded(self, payload):
        """Présente les informations collectées par le worker."""

        if not isinstance(payload, dict) or not payload.get("success"):
            error = (
                payload.get("error", "Erreur inconnue.")
                if isinstance(payload, dict)
                else "Le worker a renvoyé un résultat inattendu."
            )
            self.hardware_summary_text.setPlainText(
                f"Diagnostic impossible : {error}"
            )
            self._hardware_diagnostic_status = "Erreur de diagnostic"
            self._update_model_center_overview()
            return

        hw = payload.get("hardware", {})
        rec = payload.get("recommendations", {})
        cpu = hw.get("cpu", {})
        mem = hw.get("memory", {})
        gpu = hw.get("gpu", {})
        ort = hw.get("onnx_runtime", {})
        disk = hw.get("disk", {})

        rows = [
            "<h3>Configuration détectée</h3>",
            f"<p><b>CPU</b> : {cpu.get('physical_cores', '—')} cœurs physiques / "
            f"{cpu.get('logical_cores', '—')} logiques</p>",
            f"<p><b>RAM</b> : {mem.get('total_gb', '—')} Go total · "
            f"{mem.get('available_gb', '—')} Go disponible</p>",
        ]

        devices = gpu.get("devices", [])
        if devices:
            for device in devices:
                rows.append(
                    f"<p><b>GPU</b> : {device.get('name', 'Inconnu')} · "
                    f"{device.get('total_vram_gb', '—')} Go VRAM</p>"
                )
        else:
            rows.append(
                "<p><b>GPU CUDA</b> : non confirmé par PyTorch</p>"
            )

        rows.extend([
            f"<p><b>CUDA PyTorch</b> : "
            f"{'disponible' if gpu.get('cuda_available') else 'non confirmé dans cette installation'} "
            f"({gpu.get('cuda_version') or 'version inconnue'})</p>",
            f"<p><b>ONNX Runtime</b> : {ort.get('version', 'non installé')} · "
            f"{', '.join(ort.get('available_providers', [])) or 'aucun provider'}</p>",
            f"<p><b>Disque</b> : {disk.get('free_gb', '—')} Go libres sur "
            f"{disk.get('path', 'volume système')}</p>",
            "<hr><h3>Exemple de recommandation matérielle · YOLO26</h3>",
            "<p>Résultats COCO officiels à 640 px. Les seuils matériels sont "
            "des estimations, pas des mesures de vitesse locales.</p>",
        ])

        labels = {
            "recommended": "Adapté selon les seuils indicatifs",
            "possible": "Possible, à évaluer",
            "not_recommended": "Déconseillé pour cette configuration",
        }
        for model in rec.get("models", []):
            rows.append(
                f"<p><b>{model['name']}</b> · "
                f"{labels.get(model['status'], model['status'])}<br>"
                f"mAP50–95 : {model['map50_95']} · "
                f"Paramètres : {model['parameters_m']} M · "
                f"Calcul : {model['flops_b']} GFLOPs · "
                f"entrée : {model['input_size']} px<br>"
                "<span style='color:#d69e45'>Non activable : le pipeline actuel "
                "reste YOLOv8 ONNX. Un export ONNX et des tests d'intégration "
                "sont nécessaires.</span></p>"
            )

        rows.append(
            "<p><a href='https://docs.ultralytics.com/models/yolo26'>"
            "Documentation officielle Ultralytics YOLO26</a></p>"
        )
        if hw.get("warnings"):
            rows.append("<hr><b>Informations indisponibles</b><ul>")
            rows.extend(
                f"<li>{html.escape(str(item))}</li>"
                for item in hw["warnings"]
            )
            rows.append("</ul>")

        text_color = (
            self.hardware_summary_text.palette()
            .color(QPalette.Text)
            .name()
        )
        self.hardware_summary_text.setHtml(
            f"<html><body style='color:{text_color};"
            "font-family:Segoe UI,Arial,sans-serif;'>"
            + "".join(rows)
            + "</body></html>"
        )
        self._hardware_diagnostic_status = "Diagnostic terminé"
        self._update_model_center_overview()

    def _on_hardware_diagnostic_worker_finished(self):
        """Restaure les contrôles après la fin du diagnostic."""

        self._hardware_worker = None
        self.hardware_diagnostic_button.setEnabled(True)
        self.hardware_diagnostic_button.setText("Analyser cette machine")

    def _refresh_release_catalog(self):
        if self._release_worker is not None and self._release_worker.isRunning():
            return
        self._release_catalog_status = "Actualisation…"
        self._update_model_center_overview()
        self.refresh_releases_button.setEnabled(False)
        self.refresh_releases_button.setText("Connexion à GitHub…")
        self.release_catalog_text.setPlainText("Lecture des Releases de soirfaneabdallah/Vision-Lab…")
        self._release_worker = _ReleaseCatalogWorker(self)
        self._release_worker.completed.connect(self._on_release_catalog_loaded)
        self._release_worker.finished.connect(self._release_worker.deleteLater)
        self._release_worker.start()

    def _on_release_catalog_loaded(self, payload):
        self.refresh_releases_button.setEnabled(True)
        self.refresh_releases_button.setText("Actualiser les Releases")
        self._release_worker = None
        if not payload.get("success"):
            self.release_catalog_text.setPlainText(
                "Impossible de consulter GitHub : " + payload.get("error", "erreur inconnue")
            )
            self._release_catalog_status = "Indisponible"
            self._update_model_center_overview()
            return

        data = payload.get("data", {})
        releases = data.get("releases", [])
        if not releases:
            self.release_catalog_text.setPlainText("Aucune Release publique trouvée.")
            self._release_catalog_status = "Aucune publication"
            self._update_model_center_overview()
            return

        lines = [
            f"Dépôt : {data.get('repository', 'soirfaneabdallah/Vision-Lab')}",
            f"Releases : {len(releases)}",
            "",
        ]
        classifier_assets = []
        for release in releases:
            lines.append(f"{release.get('tag_name', 'tag inconnu')} — {release.get('name') or 'Sans titre'}")
            for asset in release.get("assets", []):
                filename = asset.get("name", "fichier inconnu")
                size_mb = asset.get("size", 0) / (1024 * 1024)
                lines.append(f"  • {filename} — {size_mb:.2f} Mo")
                lower = filename.lower()
                if ("fish" in lower or "classifier" in lower) and lower.endswith((".onnx", ".pt", ".pth")):
                    classifier_assets.append(filename)
            lines.append("")
        lines.extend(["CLASSIFICATION DES POISSONS", "=" * 30])
        if classifier_assets:
            lines.append("Poids repérés : " + ", ".join(classifier_assets))
            lines.append("Ils devront encore être contrôlés (empreinte, format et compatibilité) avant installation.")
        else:
            lines.append(
                "Aucun poids autonome de classifieur poissons (.onnx, .pt ou .pth) "
                "n'a été trouvé dans les assets des Releases consultées. "
                "Le classifieur du registre local n'est donc pas présenté comme téléchargeable."
            )
        self.release_catalog_text.setPlainText("\n".join(lines))
        self._release_catalog_status = f"{len(releases)} publication(s)"
        self._update_model_center_overview()

    # ------------------------------------------------------------------
    # Navigation entre les pages
    # ------------------------------------------------------------------
    def _arrange_pages(self, layout: QVBoxLayout, sections: tuple) -> None:
        """Répartit les groupes de réglages en pages avec menu latéral."""

        banner = QFrame()
        banner.setObjectName("banner")

        head = QVBoxLayout(banner)

        for text, name in (
            ("Paramètres", "bannerTitle"),
            ("Configuration de Vision Lab", "bannerText"),
        ):
            label = QLabel(text)
            label.setObjectName(name)
            head.addWidget(label)

        layout.addWidget(banner)

        self.settings_menu = QListWidget()
        self.settings_menu.setObjectName("settingsMenu")
        self.settings_menu.setFixedWidth(184)

        self.settings_stack = QStackedWidget()

        for group, title, description in sections:
            self.settings_menu.addItem(title)

            page = QFrame()
            page.setObjectName("card")

            box = QVBoxLayout(page)
            box.setContentsMargins(20, 18, 20, 18)

            title_label = QLabel(title)
            title_label.setObjectName("section")
            box.addWidget(title_label)

            description_label = QLabel(description)
            description_label.setObjectName("muted")
            description_label.setWordWrap(True)
            box.addWidget(description_label)

            layout.removeWidget(group)
            group.setTitle("")

            box.addSpacing(8)
            box.addWidget(group)
            box.addStretch()

            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.NoFrame)
            scroll.setWidget(page)
            self.settings_stack.addWidget(scroll)

        self.settings_menu.currentRowChanged.connect(
            self.settings_stack.setCurrentIndex
        )
        self.settings_menu.setCurrentRow(0)

        body = QHBoxLayout()
        body.addWidget(self.settings_menu)
        body.addWidget(self.settings_stack, 1)

        layout.addLayout(body, 1)

    # ------------------------------------------------------------------
    # Initialisation des paramètres
    # ------------------------------------------------------------------
    def _init_values(self, parent):
        """Initialise les widgets depuis parent.app_settings."""

        if not parent or not hasattr(parent, "app_settings"):
            self.frame_spin.setValue(10)
            self.conf_slider.setValue(40)
            self.anom_slider.setValue(90)
            self.buffer_enabled_checkbox.setChecked(True)
            self.buffer_frames_spin.setValue(60)
            return

        settings = parent.app_settings

        self.frame_spin.setValue(
            int(settings.get("frame_interval", 10))
        )
        self.conf_slider.setValue(
            int(settings.get("conf_threshold", 0.4) * 100)
        )
        self.anom_slider.setValue(
            int(settings.get("anomaly_threshold", 0.9) * 100)
        )

        self.mode_combo.setCurrentIndex(
            0 if settings.get("mode", "fish") == "fish" else 1
        )
        self.theme_combo.setCurrentIndex(
            0 if settings.get("theme", "dark") == "dark" else 1
        )

        self.save_checkbox.setChecked(
            settings.get("save_predictions", False)
        )
        self.save_mode_combo.setCurrentIndex(
            0 if settings.get("save_mode", "best") == "best" else 1
        )
        self.author_edit.setText(
            settings.get("report_author", "Vision Lab")
        )

        self.buffer_enabled_checkbox.setChecked(
            settings.get("buffer_enabled", True)
        )
        self.buffer_frames_spin.setValue(
            int(settings.get("buffer_frames", 60))
        )

        self.performance_monitoring_checkbox.setChecked(
            settings.get("performance_monitoring_enabled", False)
        )

        if (
            hasattr(parent, "processing_ctrl")
            and hasattr(parent.processing_ctrl, "duplicate_checker")
        ):
            self.folder_edit.setText(
                str(parent.processing_ctrl.duplicate_checker.output_dir)
            )
        elif hasattr(parent, "duplicate_checker"):
            self.folder_edit.setText(
                str(parent.duplicate_checker.output_dir)
            )
        else:
            self.folder_edit.setText(
                settings.get("output_dir", "output")
            )

        self.gpu_checkbox.setChecked(
            settings.get("use_gpu", False)
        )

    # ------------------------------------------------------------------
    # GPU
    # ------------------------------------------------------------------
    def _check_gpu_available(self):
        try:
            import onnxruntime as ort

            providers = ort.get_available_providers()

            return (
                "CUDAExecutionProvider" in providers
                or "TensorrtExecutionProvider" in providers
            )

        except Exception:
            return False

    def _update_gpu_info(self, gpu_available):
        if gpu_available:
            self.gpu_info_label.setText(
                "Un fournisseur d'exécution GPU compatible est disponible."
            )
            self.gpu_info_label.setStyleSheet("color: #00BFA6;")
        else:
            self.gpu_info_label.setText(
                "Aucun fournisseur GPU compatible détecté. "
                "L'inférence utilisera le CPU."
            )
            self.gpu_info_label.setStyleSheet("color: #FF5252;")

    def _on_gpu_toggled(self, checked):
        if not checked:
            return

        gpu_available = self._check_gpu_available()

        if not gpu_available:
            QMessageBox.warning(
                self,
                "GPU non disponible",
                "Aucun fournisseur GPU compatible n'a été détecté "
                "sur cette machine.\nL'inférence continuera d'utiliser le CPU.",
            )
            self.gpu_checkbox.setChecked(False)
        else:
            self._update_gpu_info(True)

    # ------------------------------------------------------------------
    # Dossier de sortie
    # ------------------------------------------------------------------
    def _browse_folder(self):
        path = QFileDialog.getExistingDirectory(
            self,
            "Choisir le dossier de sortie",
        )

        if path:
            self.folder_edit.setText(path)

    # ------------------------------------------------------------------
    # Gestion de l'affichage des modèles
    # ------------------------------------------------------------------
    def set_model_busy(self, busy: bool):
        """Active ou désactive les contrôles pendant une installation."""

        self.refresh_models_button.setEnabled(not busy)
        self.validate_model_button.setEnabled(not busy)
        self.install_model_button.setEnabled(not busy)
        self.cancel_install_button.setEnabled(busy)

    def set_model_progress(
        self,
        message: str,
        percent: int | None = None,
    ):
        self.model_progress_label.setText(message)
        self.model_progress_bar.show()

        if percent is None:
            self.model_progress_bar.setRange(0, 0)
        else:
            self.model_progress_bar.setRange(0, 100)
            self.model_progress_bar.setValue(
                max(0, min(100, int(percent)))
            )

    def reset_model_progress(self, message="Aucune opération en cours."):
        self.model_progress_bar.setRange(0, 100)
        self.model_progress_bar.setValue(0)
        self.model_progress_bar.hide()
        self.model_progress_label.setText(message)

    def selected_model_id(self):
        item = self.model_list.currentItem()

        if item is None:
            return None

        return item.data(Qt.UserRole)

    def set_model_entries(self, entries):
        """Remplace la liste affichée par les modèles du catalogue."""

        self._all_model_entries = list(entries or [])
        self._filter_model_entries()
        self._update_model_center_overview()

    def update_model_entry_status(self, model_id, status_text):
        item = self._model_items.get(model_id)

        if item is None:
            return

        name = item.text().split(" — ")[0]
        item.setText(f"{name} — {status_text}")

    def show_model_details(
        self,
        name: str,
        status: str,
        details: str,
    ):
        """Affiche une fiche technique lisible, sans exposer le JSON brut."""
        self.model_name_label.setText(name)
        self.model_status_label.setText(status)

        try:
            lines = details.splitlines()
            start = lines.index("Informations du catalogue :") + 1
            end = lines.index("État des fichiers :")
            payload = json.loads("\n".join(lines[start:end]).strip())
            model = payload.get("model", payload)
            self.model_name_label.setText(model.get("name") or name)
            installation = payload.get("installation", {})
            dependencies = payload.get("dependencies", [])

            def safe(value):
                if value is None or value == "":
                    return "Non renseigné"
                return html.escape(str(value))

            task = safe(model.get("task"))
            framework = safe(model.get("framework"))
            category = safe(model.get("category"))
            license_info = model.get("license", {})
            hardware = model.get("hardware", {})
            files = model.get("files", [])
            installed_files = installation.get("files", [])

            file_states = {
                item.get("filename"): item
                for item in installed_files
                if isinstance(item, dict)
            }
            file_rows = []
            for item in files:
                filename = item.get("filename", "Fichier inconnu")
                state = file_states.get(filename, {})
                exists = state.get("exists", False)
                badge = (
                    "<span style='color:#159b76;font-weight:600'>Présent</span>"
                    if exists
                    else "<span style='color:#d58b32;font-weight:600'>Absent</span>"
                )
                size = state.get("size_bytes")
                size_text = f"{size / (1024 * 1024):.2f} Mo" if size else "—"
                file_rows.append(
                    "<tr>"
                    f"<td>{safe(filename)}</td>"
                    f"<td>{safe(item.get('role'))}</td>"
                    f"<td>{'Obligatoire' if item.get('required', True) else 'Facultatif'}</td>"
                    f"<td>{badge}</td><td>{size_text}</td>"
                    "</tr>"
                )

            cpu_support = "Oui" if hardware.get("cpu") else "Non renseigné"
            gpu_support = "Oui" if hardware.get("gpu") else "Non renseigné"
            accelerator = safe(hardware.get("accelerator"))
            license_name = safe(license_info.get("name"))
            license_type = safe(license_info.get("type"))
            description = safe(model.get("description"))
            tags = ", ".join(model.get("tags", [])) or "Aucun"
            dependency_text = ", ".join(dependencies) if dependencies else "Aucune"
            source = model.get("source", {})
            source_text = safe(source.get("type", "Non renseignée"))

            text_color = self.model_details_text.palette().color(QPalette.Text).name()
            document = f"""
            <html><body style="font-family:Segoe UI,Arial,sans-serif;font-size:10pt;color:{text_color};">
              <div style="padding:12px;border-radius:8px;background:#263746;">
                <div style="font-size:15pt;font-weight:700;color:#ffffff;">{safe(model.get('name', name))}</div>
                <div style="color:#c8d5df;margin-top:5px;">{task} · {category} · {framework}</div>
                <div style="color:#c8d5df;margin-top:4px;">{description}</div>
              </div>
              <h3 style="margin-bottom:6px;">Caractéristiques techniques</h3>
              <table width="100%" cellspacing="0" cellpadding="6">
                <tr><td><b>Identifiant</b></td><td>{safe(model.get('id'))}</td><td><b>Source</b></td><td>{source_text}</td></tr>
                <tr><td><b>Format / framework</b></td><td>{framework}</td><td><b>Licence</b></td><td>{license_name} ({license_type})</td></tr>
                <tr><td><b>CPU</b></td><td>{cpu_support}</td><td><b>GPU</b></td><td>{gpu_support}</td></tr>
                <tr><td><b>Accélération</b></td><td>{accelerator}</td><td><b>Dépendances</b></td><td>{safe(dependency_text)}</td></tr>
              </table>
              <h3 style="margin-bottom:6px;">Fichiers du modèle</h3>
              <table width="100%" cellspacing="0" cellpadding="6" style="border-collapse:collapse;">
                <tr style="background:#33495b;color:#ffffff;">
                  <th align="left">Fichier</th><th align="left">Rôle</th><th align="left">Type</th>
                  <th align="left">État local</th><th align="left">Taille</th>
                </tr>
                {''.join(file_rows) if file_rows else '<tr><td colspan="5">Aucun fichier déclaré.</td></tr>'}
              </table>
              <h3 style="margin-bottom:6px;">Métadonnées</h3>
              <p><b>Tags :</b> {safe(tags)}</p>
              <p style="color:#a0aab4;">Les paramètres, FLOPs, résolution et scores ne sont affichés que lorsqu'ils sont documentés dans les métadonnées du modèle. Aucune valeur n'est déduite.</p>
            </body></html>
            """
            self.model_details_text.setHtml(document)
        except Exception:
            self.model_details_text.setHtml(
                "<html><body><pre style='white-space:pre-wrap;'>"
                + html.escape(details)
                + "</pre></body></html>"
            )

    def closeEvent(self, event):
        """Attend proprement la fin d'une requête GitHub en cours."""
        for worker in (
            self._release_worker,
            self._ultralytics_worker,
            self._hardware_worker,
        ):
            if worker is not None and worker.isRunning():
                worker.wait(16000)
        super().closeEvent(event)

    # ------------------------------------------------------------------
    # Accesseurs des paramètres
    # ------------------------------------------------------------------
    def get_theme(self):
        return (
            "dark"
            if self.theme_combo.currentIndex() == 0
            else "light"
        )

    def get_mode(self):
        return (
            "fish"
            if self.mode_combo.currentIndex() == 0
            else "waste"
        )

    def get_save_mode(self):
        return (
            "best"
            if self.save_mode_combo.currentIndex() == 0
            else "all"
        )

    def get_use_gpu(self):
        return self.gpu_checkbox.isChecked()

    def get_author(self):
        return self.author_edit.text().strip() or "Vision Lab"

    def get_buffer_enabled(self):
        return self.buffer_enabled_checkbox.isChecked()

    def get_buffer_frames(self):
        return self.buffer_frames_spin.value()

    def get_performance_monitoring_enabled(self):
        return self.performance_monitoring_checkbox.isChecked()
