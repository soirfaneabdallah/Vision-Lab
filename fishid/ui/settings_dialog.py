
# fishid/ui/settings_dialog.py

import html
import json
import threading
from pathlib import Path
import shutil

from PySide6.QtGui import QDesktopServices
from PySide6.QtCore import QUrl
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
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QPalette
from fishid.utils import add_logo_to_dialog
from fishid.ui.theme import DARK_THEME, LIGHT_THEME


class _ReleaseCatalogWorker(QThread):
    completed = Signal(object)

    def run(self):
        try:
            from fishid.services.release_catalog_service import fetch_vision_lab_releases
            from fishid.services.model_release_service import fetch_published_models
            data = fetch_vision_lab_releases()
            try:
                published_models = fetch_published_models()
            except Exception as exc:
                published_models = {"models": [], "error": str(exc)}
            self.completed.emit({
                "success": True,
                "data": data,
                "published_models": published_models,
            })
        except Exception as exc:
            self.completed.emit({"success": False, "error": str(exc)})


class _ModelVersionDownloadWorker(QThread):
    """Télécharge une version publiée hors du thread graphique."""

    progress = Signal(str, int, int)
    completed = Signal(object)

    def __init__(self, model, models_root):
        super().__init__()
        self.model = dict(model)
        self.models_root = str(models_root)
        self.cancel_event = threading.Event()

    def cancel(self):
        self.cancel_event.set()

    def run(self):
        try:
            from fishid.services.model_release_service import download_model_version

            result = download_model_version(
                self.model,
                self.models_root,
                cancel_event=self.cancel_event,
                progress_callback=lambda name, received, total: self.progress.emit(
                    str(name), int(received), int(total)
                ),
            )
            self.completed.emit({"success": True, "result": result})
        except Exception as exc:
            self.completed.emit({"success": False, "error": str(exc)})


class _HardwareDiagnosticWorker(QThread):
    """Collecte les informations matérielles hors du thread graphique."""

    completed = Signal(object)

    def run(self):
        try:
            from fishid.core.diagnostics import collect_diagnostics

            report = collect_diagnostics(
                include_hardware=True,
                consent=True,
            )
            hardware = report.get("hardware", {})

            self.completed.emit({
                "success": True,
                "hardware": hardware,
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
        self._model_download_worker = None
        self._pending_model_download = None
        self._last_hardware_report = None
        self._published_model_entries = []
        self._hardware_worker = None
        self._pipeline_detector_state = "Non disponible"
        self._active_model_version = None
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
        mode_layout.addWidget(QLabel("Mode de travail"))
        mode_layout.addStretch()
        self._mode_value = "fish"
        self.mode_value_label = QLabel("Poissons")
        self.mode_value_label.setObjectName("settingsPageCaption")
        self.mode_value_label.setToolTip(
            "Le mode se modifie depuis le menu principal « Mode »."
        )
        mode_layout.addWidget(self.mode_value_label)
        general_layout.addLayout(mode_layout)

        theme_layout = QHBoxLayout()
        theme_layout.addWidget(QLabel("Apparence"))
        theme_layout.addStretch()
        self.theme_toggle = QPushButton()
        self.theme_toggle.setObjectName("themeToggle")
        self.theme_toggle.setCheckable(True)
        self.theme_toggle.setMinimumWidth(142)
        self.theme_toggle.setToolTip("Basculer entre le thème sombre et le thème clair")
        self.theme_toggle.toggled.connect(self._on_theme_toggled)
        theme_layout.addWidget(self.theme_toggle)
        general_layout.addLayout(theme_layout)

        author_layout = QHBoxLayout()
        author_layout.addWidget(QLabel("Auteur du rapport :"))

        self.author_edit = QLineEdit()
        self.author_edit.setPlaceholderText("Nom de l'auteur")

        author_layout.addWidget(self.author_edit)
        general_layout.addLayout(author_layout)

        research_group = QGroupBox("Métadonnées de recherche")
        research_layout = QVBoxLayout(research_group)
        research_layout.setSpacing(8)

        self.research_institution_edit = QLineEdit()
        self.research_institution_edit.setPlaceholderText("Laboratoire, université ou institution")
        institution_row = QHBoxLayout()
        institution_row.addWidget(QLabel("Institution :"))
        institution_row.addWidget(self.research_institution_edit)
        research_layout.addLayout(institution_row)

        self.research_project_edit = QLineEdit()
        self.research_project_edit.setPlaceholderText("Nom ou identifiant du projet")
        project_row = QHBoxLayout()
        project_row.addWidget(QLabel("Projet :"))
        project_row.addWidget(self.research_project_edit)
        research_layout.addLayout(project_row)

        self.research_dataset_edit = QLineEdit()
        self.research_dataset_edit.setPlaceholderText("Nom, version ou provenance du jeu de données")
        dataset_row = QHBoxLayout()
        dataset_row.addWidget(QLabel("Jeu de données :"))
        dataset_row.addWidget(self.research_dataset_edit)
        research_layout.addLayout(dataset_row)

        self.research_protocol_edit = QLineEdit()
        self.research_protocol_edit.setPlaceholderText("Protocole, campagne ou référence expérimentale")
        protocol_row = QHBoxLayout()
        protocol_row.addWidget(QLabel("Protocole :"))
        protocol_row.addWidget(self.research_protocol_edit)
        research_layout.addLayout(protocol_row)

        research_info = QLabel(
            "Ces métadonnées sont conservées localement et ajoutées aux rapports PDF "
            "pour faciliter la traçabilité des analyses."
        )
        research_info.setObjectName("muted")
        research_info.setWordWrap(True)
        research_layout.addWidget(research_info)
        general_layout.addWidget(research_group)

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
        self.save_checkbox.setToolTip("Enregistre les images annotées produites pendant les analyses.")
        self.save_checkbox.toggled.connect(self._sync_save_controls)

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

        self.browse_folder_button = QPushButton("Parcourir…")
        self.browse_folder_button.setProperty("class", "controlButton")
        self.browse_folder_button.clicked.connect(self._browse_folder)

        folder_layout.addWidget(self.browse_folder_button)
        save_layout.addLayout(folder_layout)

        storage_actions = QHBoxLayout()
        self.open_output_folder_button = QPushButton("Ouvrir le dossier")
        self.open_output_folder_button.setProperty("class", "controlButton")
        self.open_output_folder_button.setToolTip(
            "Ouvre le dossier de sortie dans l'explorateur de fichiers."
        )
        self.open_output_folder_button.clicked.connect(self._open_output_folder)
        storage_actions.addWidget(self.open_output_folder_button)

        self.check_storage_button = QPushButton("Vérifier l'espace disque")
        self.check_storage_button.setProperty("class", "controlButton")
        self.check_storage_button.setToolTip(
            "Affiche l'espace libre sur le volume qui contient le dossier de sortie."
        )
        self.check_storage_button.clicked.connect(self._check_output_storage)
        storage_actions.addWidget(self.check_storage_button)
        storage_actions.addStretch()
        save_layout.addLayout(storage_actions)

        self.storage_info_label = QLabel(
            "L'espace disque sera vérifié uniquement à votre demande."
        )
        self.storage_info_label.setObjectName("muted")
        self.storage_info_label.setWordWrap(True)
        save_layout.addWidget(self.storage_info_label)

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
        self.frame_spin.setToolTip("Traite une image sur N. Une valeur basse améliore la finesse temporelle, mais augmente la charge de calcul.")
        self.frame_spin.setSuffix(" frames")

        interval_layout.addWidget(self.frame_spin)
        interval_layout.addStretch()
        analysis_layout.addLayout(interval_layout)

        event_gap_layout = QHBoxLayout()
        event_gap_layout.addWidget(QLabel("Confirmer une disparition après :"))
        self.event_gap_spin = QSpinBox()
        self.event_gap_spin.setRange(1, 60)
        self.event_gap_spin.setSuffix(" frames analysées")
        self.event_gap_spin.setToolTip(
            "Nombre de frames analysées consécutives sans retrouver une piste avant de signaler sa disparition. "
            "Une valeur élevée évite les événements dus aux occultations, mais retarde leur signalement."
        )
        event_gap_layout.addWidget(self.event_gap_spin)
        event_gap_layout.addStretch()
        analysis_layout.addLayout(event_gap_layout)

        conf_layout = QHBoxLayout()
        conf_layout.addWidget(
            QLabel("Seuil minimal de confiance de détection :")
        )

        self.conf_slider = QSlider(Qt.Horizontal)
        self.conf_slider.setRange(10, 99)
        self.conf_slider.setToolTip("Confiance minimale exigée pour conserver une détection. Une valeur élevée réduit les faux positifs, mais peut écarter des objets difficiles.")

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
        self.anom_slider.setToolTip("Seuil du détecteur d’anomalies, lorsqu’il est disponible. Les objets sous ce seuil peuvent être signalés comme inconnus.")

        self.anom_label = QLabel("90%")
        self.anom_label.setFixedWidth(35)
        self.anom_label.setAlignment(Qt.AlignCenter)

        self.anom_slider.valueChanged.connect(
            lambda value: self.anom_label.setText(f"{value}%")
        )

        anom_layout.addWidget(self.anom_slider)
        anom_layout.addWidget(self.anom_label)
        analysis_layout.addLayout(anom_layout)

        self.review_each_prediction_checkbox = QCheckBox(
            "Mettre en pause après chaque frame contenant une prédiction"
        )
        self.review_each_prediction_checkbox.setToolTip(
            "Après une frame analysée contenant au moins une détection, "
            "la lecture se met en pause pour examiner et corriger les objets "
            "détectés. Si plusieurs objets sont présents dans la même frame, "
            "ils peuvent être corrigés avant de reprendre la lecture."
        )
        analysis_layout.addWidget(self.review_each_prediction_checkbox)

        review_info = QLabel(
            "Mode de révision manuelle : la lecture reprend uniquement lorsque "
            "vous cliquez sur Lecture. Désactivé par défaut."
        )
        review_info.setObjectName("muted")
        review_info.setWordWrap(True)
        analysis_layout.addWidget(review_info)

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
        self.model_center_runtime_value = QLabel("Détecteur métier requis")
        self.model_center_runtime_value.setObjectName("modelHeroRuntimeValue")
        self.model_center_runtime_note = QLabel(
            "Vision Lab utilise uniquement des composants spécialisés et validés pour ses pipelines."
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
        remote_model_row = QHBoxLayout()
        self.remote_model_combo = QComboBox()
        self.remote_model_combo.setMinimumWidth(220)
        self.remote_model_combo.setToolTip(
            "Versions de modèles déclarées dans les manifestes des Releases GitHub."
        )
        remote_model_row.addWidget(self.remote_model_combo, 1)
        self.download_remote_model_button = QPushButton("Télécharger le modèle")
        self.download_remote_model_button.setObjectName("primary")
        self.download_remote_model_button.setEnabled(False)
        self.download_remote_model_button.clicked.connect(
            self._download_selected_model_version
        )
        remote_model_row.addWidget(self.download_remote_model_button)
        release_layout.addLayout(remote_model_row)
        self.remote_model_status_label = QLabel(
            "Aucun catalogue distant chargé."
        )
        self.remote_model_status_label.setWordWrap(True)
        self.remote_model_status_label.setObjectName("muted")
        release_layout.addWidget(self.remote_model_status_label)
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

        self.refresh_models_button = QPushButton("Actualiser les modèles")
        self.refresh_models_button.setProperty("class", "controlButton")
        self.refresh_models_button.setToolTip("Recharger la liste des modèles locaux et disponibles.")
        model_actions.addWidget(self.refresh_models_button)

        self.validate_model_button = QPushButton("Vérifier le modèle")
        self.validate_model_button.setProperty("class", "controlButton")
        self.validate_model_button.setToolTip("Contrôler l'intégrité et la compatibilité du modèle sélectionné.")
        model_actions.addWidget(self.validate_model_button)

        self.install_model_button = QPushButton("Installer le modèle")
        self.install_model_button.setObjectName("primary")
        model_actions.addWidget(self.install_model_button)

        self.cancel_install_button = QPushButton("Arrêter l'installation")
        self.cancel_install_button.setProperty("class", "controlButton")
        self.cancel_install_button.setToolTip("Interrompre uniquement le téléchargement ou l'installation en cours.")
        self.cancel_install_button.setEnabled(False)
        model_actions.addWidget(self.cancel_install_button)

        local_layout.addLayout(model_actions)

        # Sélection indépendante de la version active de chaque pipeline.
        version_group = QGroupBox("Versions installées et modèle actif")
        version_layout = QHBoxLayout(version_group)
        version_layout.addWidget(QLabel("Pipeline"))
        self.model_pipeline_combo = QComboBox()
        self.model_pipeline_combo.addItem("Poissons", "fish")
        self.model_pipeline_combo.addItem("Déchets", "waste")
        self.model_pipeline_combo.setToolTip(
            "Les versions des pipelines poissons et déchets sont indépendantes."
        )
        version_layout.addWidget(self.model_pipeline_combo)
        version_layout.addWidget(QLabel("Version installée"))
        self.model_version_combo = QComboBox()
        self.model_version_combo.setMinimumWidth(150)
        self.model_version_combo.currentIndexChanged.connect(
            self._update_activate_model_version_state
        )
        self.model_version_combo.setToolTip(
            "Seules les versions complètes présentes sur cet ordinateur sont proposées."
        )
        version_layout.addWidget(self.model_version_combo, 1)
        self.activate_model_version_button = QPushButton("Utiliser cette version")
        self.activate_model_version_button.setProperty("class", "controlButton")
        self.activate_model_version_button.setEnabled(False)
        version_layout.addWidget(self.activate_model_version_button)
        local_layout.addWidget(version_group)

        self.model_version_status_label = QLabel(
            "Les versions téléchargées apparaîtront ici."
        )
        self.model_version_status_label.setWordWrap(True)
        self.model_version_status_label.setObjectName("muted")
        local_layout.addWidget(self.model_version_status_label)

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

        # Espace consacré exclusivement aux composants métier de Vision Lab.
        pipeline_page = QWidget()
        pipeline_layout = QVBoxLayout(pipeline_page)
        pipeline_layout.setContentsMargins(0, 0, 0, 0)
        pipeline_layout.setSpacing(12)

        pipeline_intro = QLabel(
            "Vision Lab utilise uniquement les modèles validés pour ses propres "
            "pipelines. Aucun catalogue de checkpoints génériques ni téléchargement "
            "de modèles tiers n'est proposé ici."
        )
        pipeline_intro.setWordWrap(True)
        pipeline_intro.setObjectName("modelCenterStatus")
        pipeline_layout.addWidget(pipeline_intro)

        detector_card = QGroupBox("Détection des objets")
        detector_card.setObjectName("modelCenterCard")
        detector_layout = QVBoxLayout(detector_card)
        detector_layout.setSpacing(8)
        self.pipeline_detector_status = QLabel(
            "Aucun détecteur spécialisé Vision Lab n'est actuellement installé."
        )
        self.pipeline_detector_status.setWordWrap(True)
        self.pipeline_detector_status.setObjectName("modelSourceState")
        detector_layout.addWidget(self.pipeline_detector_status)
        detector_note = QLabel(
            "Le détecteur doit être entraîné et validé sur les données de Vision Lab "
            "avant d'être distribué. Les anciens poids COCO génériques ne sont pas "
            "utilisés comme détecteur métier."
        )
        detector_note.setWordWrap(True)
        detector_note.setObjectName("muted")
        detector_layout.addWidget(detector_note)
        pipeline_layout.addWidget(detector_card)

        classifiers_card = QGroupBox("Classificateurs métier")
        classifiers_card.setObjectName("modelCenterCard")
        classifiers_layout = QVBoxLayout(classifiers_card)
        classifiers_layout.setSpacing(10)

        self.pipeline_fish_classifier_status = QLabel("Poissons · DINOv2 + classifieur")
        self.pipeline_fish_classifier_status.setWordWrap(True)
        classifiers_layout.addWidget(self.pipeline_fish_classifier_status)

        self.pipeline_waste_classifier_status = QLabel("Déchets · classifieur direct")
        self.pipeline_waste_classifier_status.setWordWrap(True)
        classifiers_layout.addWidget(self.pipeline_waste_classifier_status)

        pipeline_layout.addWidget(classifiers_card)
        pipeline_layout.addStretch()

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
                "Pipelines métier",
                "2",
                "Poissons et déchets, avec leurs classifieurs dédiés.",
            )
        )

        metrics_row.addWidget(local_metric, 1)
        metrics_row.addWidget(installed_metric, 1)
        metrics_row.addWidget(candidate_metric, 1)
        overview_layout.addLayout(metrics_row)

        validation_card = QFrame()
        validation_card.setObjectName("modelOverviewCard")
        validation_layout = QVBoxLayout(validation_card)
        validation_layout.setContentsMargins(16, 14, 16, 14)
        validation_layout.setSpacing(10)

        validation_title = QLabel("Cycle de validation avant activation")
        validation_title.setObjectName("modelOverviewTitle")
        validation_description = QLabel(
            "Un modèle du registre n'est pas automatiquement activable. Vision Lab "
            "vérifie son intégrité, son format, son pré/post-traitement et son "
            "comportement sur des séquences réelles."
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
            "Détecteur métier Vision Lab",
            self._pipeline_detector_state,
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
        self.model_center_tabs.addTab(pipeline_page, "Pipelines Vision Lab")
        self.model_center_tabs.addTab(hardware_card, "Compatibilité matérielle")
        self.model_center_tabs.addTab(release_card, "Releases Vision Lab")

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
            ("Pipelines", "État des composants métier Vision Lab"),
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

        # ================================================================
        # Pages et navigation
        # ================================================================
        self._arrange_pages(
            layout,
            (
                (
                    general_group,
                    "Général",
                    "Mode courant, thème et identité des rapports",
                ),
                (
                    analysis_group,
                    "Analyse et classification",
                    "Fréquence d'analyse et seuils de confiance / anomalie",
                ),
                (
                    buffer_group,
                    "Lecture et performances",
                    "Préchargement des images pour fluidifier la lecture",
                ),
                (
                    save_group,
                    "Stockage et sauvegarde",
                    "Images de prédiction, dossier de sortie et espace disque",
                ),
                (
                    advanced_group,
                    "Accélération matérielle",
                    "GPU, surveillance des performances et disponibilité du matériel",
                ),
                (
                    models_group,
                    "Centre de modèles",
                    "Bibliothèque locale, pipelines métier, compatibilité et publications",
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
    # Model Center : bibliothèque et pipelines Vision Lab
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

        self.overview_candidate_value.setText("2")
        self.overview_candidate_caption.setText(
            "Pipelines poissons et déchets gérés par Vision Lab."
        )

        self.overview_external_state.setText(self._pipeline_detector_state)
        self.overview_hardware_state.setText(self._hardware_diagnostic_status)
        self.overview_releases_state.setText(self._release_catalog_status)

    def showEvent(self, event):
        super().showEvent(event)

    def hideEvent(self, event):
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

    def update_active_detector_display(self, model_manager):
        """Présente l'état réel des modèles métier chargés par Vision Lab."""

        states = model_manager.get_model_states()
        detector_loaded = bool(states.get("yolo", False))
        generic = bool(getattr(model_manager, "generic_detector", False))

        if detector_loaded and not generic:
            name = model_manager.get_active_detector_name()
            detector_text = f"Détecteur spécialisé actif : {name} · ONNX"
            self._pipeline_detector_state = "Actif"
            self.model_center_runtime_value.setText(f"{name} · ONNX")
            self.model_center_runtime_note.setText(
                "Détecteur spécialisé chargé par le runtime Vision Lab."
            )
        else:
            detector_text = (
                "Aucun détecteur spécialisé Vision Lab n'est installé. "
                "Les poids génériques ne sont pas utilisés."
            )
            self._pipeline_detector_state = "À préparer"
            self.model_center_runtime_value.setText("Détecteur métier requis")
            self.model_center_runtime_note.setText(
                "La localisation des objets sera activée après intégration "
                "d'un détecteur entraîné et validé sur les données du projet."
            )

        self.pipeline_detector_status.setText(detector_text)

        fish_ready = bool(states.get("dinov2") and states.get("fish"))
        waste_ready = bool(states.get("waste_direct"))
        self.pipeline_fish_classifier_status.setText(
            "Poissons · DINOv2 + classifieur : "
            + ("chargés" if fish_ready else "incomplets ou indisponibles")
        )
        self.pipeline_waste_classifier_status.setText(
            "Déchets · classifieur direct : "
            + ("chargé" if waste_ready else "indisponible")
        )
        self.overview_external_state.setText(self._pipeline_detector_state)
        self._update_model_center_overview()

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
        self._last_hardware_report = hw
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
        ])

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

    def _download_selected_model_version(self):
        if self._model_download_worker is not None and self._model_download_worker.isRunning():
            return
        if self._hardware_worker is not None and self._hardware_worker.isRunning():
            QMessageBox.information(
                self,
                "Diagnostic en cours",
                "Attendez la fin du diagnostic matériel avant de télécharger un modèle.",
            )
            return
        index = self.remote_model_combo.currentIndex()
        if index < 0:
            return
        model = self.remote_model_combo.itemData(index)
        if not isinstance(model, dict):
            return

        main_window = self.parent()
        manager = getattr(main_window, "model_manager", None)
        root = getattr(manager, "user_models_dir", None)
        if root is None:
            QMessageBox.warning(self, "Gestion des modèles", "Dossier utilisateur des modèles indisponible.")
            return

        requirements = model.get("requirements", {})
        requirement_lines = [
            f"{label} : {requirements[key]} Go"
            for key, label in (
                ("ram_gb", "RAM"),
                ("disk_gb", "Espace disque"),
                ("vram_gb", "VRAM"),
            )
            if requirements.get(key) is not None
        ]
        message = (
            f"Télécharger {model.get('name') or model.get('id')} "
            f"({model.get('pipeline')} · {model.get('version')}) ?"
        )
        if requirement_lines:
            message += "\n\nConfiguration recommandée :\n" + "\n".join(requirement_lines)
        message += (
            "\n\nVision Lab vérifiera localement les ressources de cette machine. "
            "En cas d'avertissement, vous pourrez tout de même continuer. "
            "Les fichiers seront contrôlés par SHA-256."
        )
        answer = QMessageBox.question(
            self,
            "Confirmer le téléchargement",
            message,
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return

        self._pending_model_download = model
        self.download_remote_model_button.setEnabled(False)
        self.download_remote_model_button.setText("Vérification matérielle…")
        self.remote_model_status_label.setText(
            "Analyse locale des ressources avant téléchargement…"
        )
        self._hardware_worker = _HardwareDiagnosticWorker(self)
        self._hardware_worker.completed.connect(self._on_hardware_diagnostic_loaded)
        self._hardware_worker.completed.connect(self._continue_model_download_after_hardware)
        self._hardware_worker.finished.connect(self._on_hardware_diagnostic_worker_finished)
        self._hardware_worker.finished.connect(self._hardware_worker.deleteLater)
        self._hardware_worker.start()

    def _continue_model_download_after_hardware(self, payload):
        model = self._pending_model_download
        self._pending_model_download = None
        if not isinstance(model, dict):
            self.download_remote_model_button.setEnabled(True)
            self.download_remote_model_button.setText("Télécharger le modèle")
            return

        from fishid.core.model_version_store import assess_hardware_compatibility
        hardware = payload.get("hardware", {}) if isinstance(payload, dict) and payload.get("success") else {}
        assessment = assess_hardware_compatibility(
            model.get("requirements", {}),
            hardware,
        )
        warnings = list(assessment.get("warnings", []))
        unknown = list(assessment.get("unknown", []))
        if not (isinstance(payload, dict) and payload.get("success")):
            warnings.append("Le diagnostic matériel n'a pas pu être terminé.")
        if unknown:
            warnings.append(
                "Ressources non vérifiées : " + ", ".join(unknown) + "."
            )
        if warnings:
            answer = QMessageBox.warning(
                self,
                "Compatibilité matérielle à vérifier",
                "\n".join(warnings)
                + "\n\nLe téléchargement reste possible, mais les performances "
                "ou le chargement du modèle ne sont pas garantis. Continuer ?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                self.download_remote_model_button.setEnabled(True)
                self.download_remote_model_button.setText("Télécharger le modèle")
                self.remote_model_status_label.setText(
                    "Téléchargement annulé après l'avertissement matériel."
                )
                return
        self._start_model_version_download(model)

    def _start_model_version_download(self, model):
        main_window = self.parent()
        manager = getattr(main_window, "model_manager", None)
        root = getattr(manager, "user_models_dir", None)
        if root is None:
            self.download_remote_model_button.setEnabled(True)
            self.download_remote_model_button.setText("Télécharger le modèle")
            QMessageBox.warning(self, "Gestion des modèles", "Dossier utilisateur des modèles indisponible.")
            return
        self.download_remote_model_button.setText("Téléchargement…")
        self.remote_model_status_label.setText("Préparation du téléchargement vérifié…")
        self._model_download_worker = _ModelVersionDownloadWorker(model, root)
        self._model_download_worker.progress.connect(self._on_model_version_download_progress)
        self._model_download_worker.completed.connect(self._on_model_version_download_completed)
        self._model_download_worker.finished.connect(self._model_download_worker.deleteLater)
        self._model_download_worker.start()

    def _on_model_version_download_progress(self, filename, received, total):
        if total > 0:
            percent = int(min(100, received * 100 / total))
            self.remote_model_status_label.setText(
                f"{filename} · {received / (1024 * 1024):.1f} / "
                f"{total / (1024 * 1024):.1f} Mo · {percent}%"
            )
        else:
            self.remote_model_status_label.setText(
                f"{filename} · {received / (1024 * 1024):.1f} Mo reçus"
            )

    def _on_model_version_download_completed(self, payload):
        self._model_download_worker = None
        self.download_remote_model_button.setEnabled(True)
        self.download_remote_model_button.setText("Télécharger le modèle")
        if not payload.get("success"):
            self.remote_model_status_label.setText(
                "Échec du téléchargement : " + str(payload.get("error", "erreur inconnue"))
            )
            QMessageBox.warning(
                self,
                "Téléchargement impossible",
                str(payload.get("error", "Erreur inconnue.")),
            )
            return

        result = payload.get("result", {})
        pipeline = result.get("pipeline", "fish")
        version = result.get("version")
        manager = getattr(self.parent(), "model_manager", None)
        store = getattr(manager, "version_store", None)
        if store is not None:
            entries = store.list_installed(pipeline)
            active = store.get_selection().get(pipeline)
            self.set_installed_model_versions(entries, pipeline, active)
        self.remote_model_status_label.setText(
            f"Version {version} téléchargée et vérifiée. "
            "Elle est installée mais n'est pas activée automatiquement."
        )
        QMessageBox.information(
            self,
            "Téléchargement terminé",
            f"La version {version} est installée. Vous pouvez maintenant la sélectionner "
            "dans « Versions installées et modèle actif ».",
        )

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
        published = payload.get("published_models", {})
        self._published_model_entries = list(published.get("models", []))
        self.remote_model_combo.clear()
        for model in self._published_model_entries:
            label = (
                f"{model.get('name') or model.get('id')} · "
                f"{model.get('pipeline')} · {model.get('version')}"
            )
            self.remote_model_combo.addItem(label, model)
        self.download_remote_model_button.setEnabled(bool(self._published_model_entries))
        if self._published_model_entries:
            self.remote_model_status_label.setText(
                f"{len(self._published_model_entries)} version(s) de modèle publiées et téléchargeables."
            )
        else:
            self.remote_model_status_label.setText(
                "Aucun manifeste visionlab-models.json trouvé dans les Releases. "
                + str(published.get("error", ""))
            )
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
        """Construit une navigation de paramètres claire, filtrable et cohérente."""

        header = QFrame()
        header.setObjectName("settingsHeader")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(20, 16, 20, 16)
        header_layout.setSpacing(18)

        intro = QVBoxLayout()
        intro.setSpacing(4)
        title = QLabel("Paramètres")
        title.setObjectName("settingsHeaderTitle")
        subtitle = QLabel(
            "Personnalisez l’analyse, les performances, les sorties et les modèles "
            "de Vision Lab."
        )
        subtitle.setObjectName("settingsHeaderCaption")
        subtitle.setWordWrap(True)
        intro.addWidget(title)
        intro.addWidget(subtitle)
        header_layout.addLayout(intro, 1)

        badge = QLabel("CONFIGURATION LOCALE")
        badge.setObjectName("settingsHeaderBadge")
        badge.setAlignment(Qt.AlignCenter)
        header_layout.addWidget(badge, 0, Qt.AlignVCenter)
        layout.addWidget(header)

        search_row = QHBoxLayout()
        self.settings_search_edit = QLineEdit()
        self.settings_search_edit.setObjectName("settingsSearch")
        self.settings_search_edit.setClearButtonEnabled(True)
        self.settings_search_edit.setPlaceholderText(
            "Rechercher une rubrique : apparence, analyse, stockage, GPU…"
        )
        self.settings_search_edit.textChanged.connect(
            self._filter_settings_pages
        )
        search_row.addWidget(self.settings_search_edit, 1)

        self.settings_search_status = QLabel(
            f"{len(sections)} rubriques disponibles"
        )
        self.settings_search_status.setObjectName("settingsSearchStatus")
        search_row.addWidget(self.settings_search_status)
        layout.addLayout(search_row)

        self.settings_menu = QListWidget()
        self.settings_menu.setObjectName("settingsMenu")
        self.settings_menu.setFixedWidth(238)
        self.settings_menu.setSpacing(4)
        self.settings_stack = QStackedWidget()

        for group, page_title, description in sections:
            item = QListWidgetItem(page_title)
            item.setToolTip(description)
            item.setData(Qt.UserRole, f"{page_title} {description}".casefold())
            self.settings_menu.addItem(item)

            page = QFrame()
            page.setObjectName("settingsPageCard")
            page_layout = QVBoxLayout(page)
            page_layout.setContentsMargins(22, 20, 22, 20)
            page_layout.setSpacing(12)

            heading = QLabel(page_title)
            heading.setObjectName("settingsPageTitle")
            page_layout.addWidget(heading)

            caption = QLabel(description)
            caption.setObjectName("settingsPageCaption")
            caption.setWordWrap(True)
            page_layout.addWidget(caption)

            layout.removeWidget(group)
            group.setTitle("")
            page_layout.addSpacing(5)
            page_layout.addWidget(group)
            page_layout.addStretch(1)

            scroll = QScrollArea()
            scroll.setObjectName("settingsScroll")
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.NoFrame)
            scroll.setWidget(page)
            self.settings_stack.addWidget(scroll)

        self.settings_menu.currentRowChanged.connect(
            self.settings_stack.setCurrentIndex
        )
        self.settings_menu.setCurrentRow(0)

        body = QHBoxLayout()
        body.setSpacing(14)
        body.addWidget(self.settings_menu)
        body.addWidget(self.settings_stack, 1)
        layout.addLayout(body, 1)

        footer = QHBoxLayout()
        self.settings_feedback_label = QLabel(
            "Les modifications sont enregistrées uniquement après validation."
        )
        self.settings_feedback_label.setObjectName("settingsFooter")
        footer.addWidget(self.settings_feedback_label, 1)

        self.export_settings_button = QPushButton("Exporter la configuration")
        self.export_settings_button.setObjectName("subtleButton")
        self.export_settings_button.setToolTip(
            "Enregistre les préférences Vision Lab dans un fichier JSON."
        )
        self.export_settings_button.clicked.connect(self._export_settings)
        footer.addWidget(self.export_settings_button)

        self.import_settings_button = QPushButton("Importer")
        self.import_settings_button.setObjectName("subtleButton")
        self.import_settings_button.setToolTip(
            "Charge une configuration JSON sans l'appliquer avant validation."
        )
        self.import_settings_button.clicked.connect(self._import_settings)
        footer.addWidget(self.import_settings_button)

        self.restore_defaults_button = QPushButton("Valeurs par défaut")
        self.restore_defaults_button.setObjectName("subtleButton")
        self.restore_defaults_button.clicked.connect(self._restore_defaults)
        footer.addWidget(self.restore_defaults_button)
        layout.addLayout(footer)

    def _filter_settings_pages(self, query: str = "") -> None:
        """Filtre la navigation sans supprimer ni modifier les réglages."""
        needle = (query or "").strip().casefold()
        visible_rows = []
        for index in range(self.settings_menu.count()):
            item = self.settings_menu.item(index)
            haystack = str(item.data(Qt.UserRole) or item.text()).casefold()
            visible = not needle or needle in haystack
            item.setHidden(not visible)
            if visible:
                visible_rows.append(index)

        self.settings_search_status.setText(
            f"{len(visible_rows)} rubrique(s) trouvée(s)"
            if needle else f"{len(visible_rows)} rubriques disponibles"
        )
        if visible_rows:
            current = self.settings_menu.currentRow()
            if current not in visible_rows:
                self.settings_menu.setCurrentRow(visible_rows[0])
            self.settings_feedback_label.setText(
                "Les modifications sont enregistrées uniquement après validation."
            )
        else:
            self.settings_feedback_label.setText(
                "Aucune rubrique ne correspond. Essayez un autre terme."
            )

    def _configuration_payload(self) -> dict:
        """Construit un instantané des préférences visibles."""
        return {
            "format": "vision-lab-settings",
            "version": 1,
            "mode": self.get_mode(),
            "theme": self.get_theme(),
            "report_author": self.get_author(),
            "research_institution": self.research_institution_edit.text().strip(),
            "research_project": self.research_project_edit.text().strip(),
            "research_dataset": self.research_dataset_edit.text().strip(),
            "research_protocol": self.research_protocol_edit.text().strip(),
            "save_predictions": self.save_checkbox.isChecked(),
            "save_mode": self.get_save_mode(),
            "output_dir": self.folder_edit.text().strip(),
            "frame_interval": self.frame_spin.value(),
            "event_gap_frames": self.event_gap_spin.value(),
            "conf_threshold": self.conf_slider.value() / 100.0,
            "anomaly_threshold": self.anom_slider.value() / 100.0,
            "buffer_enabled": self.get_buffer_enabled(),
            "buffer_frames": self.get_buffer_frames(),
            "performance_monitoring_enabled": (
                self.get_performance_monitoring_enabled()
            ),
            "use_gpu": self.get_use_gpu(),
        }

    def _export_settings(self) -> None:
        """Exporte les préférences dans un fichier JSON lisible."""
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Exporter la configuration",
            "vision-lab-settings.json",
            "Configuration JSON (*.json)",
        )
        if not path:
            return
        if not path.lower().endswith(".json"):
            path += ".json"
        try:
            Path(path).write_text(
                json.dumps(
                    self._configuration_payload(),
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            self.settings_feedback_label.setText(
                f"Configuration exportée : {Path(path).name}"
            )
        except OSError as exc:
            QMessageBox.warning(
                self,
                "Export impossible",
                f"Impossible d'écrire le fichier :\\n{exc}",
            )

    def _import_settings(self) -> None:
        """Importe uniquement les préférences connues, sans toucher aux modèles."""
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Importer une configuration",
            "",
            "Configuration JSON (*.json)",
        )
        if not path:
            return
        try:
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("Le fichier doit contenir un objet JSON.")
            if payload.get("format") not in (None, "vision-lab-settings"):
                raise ValueError("Ce fichier ne correspond pas à une configuration Vision Lab.")

            if "mode" in payload:
                self.set_mode(payload["mode"])
            if "theme" in payload:
                self.set_theme(payload["theme"])
            if "report_author" in payload:
                self.author_edit.setText(str(payload["report_author"]))
            if "research_institution" in payload:
                self.research_institution_edit.setText(str(payload["research_institution"]))
            if "research_project" in payload:
                self.research_project_edit.setText(str(payload["research_project"]))
            if "research_dataset" in payload:
                self.research_dataset_edit.setText(str(payload["research_dataset"]))
            if "research_protocol" in payload:
                self.research_protocol_edit.setText(str(payload["research_protocol"]))
            if "save_predictions" in payload:
                self.save_checkbox.setChecked(bool(payload["save_predictions"]))
            if "save_mode" in payload:
                self.save_mode_combo.setCurrentIndex(
                    0 if payload["save_mode"] == "best" else 1
                )
            if "output_dir" in payload:
                self.folder_edit.setText(str(payload["output_dir"]))
            if "frame_interval" in payload:
                self.frame_spin.setValue(int(payload["frame_interval"]))
            if "event_gap_frames" in payload:
                self.event_gap_spin.setValue(int(payload["event_gap_frames"]))
            if "conf_threshold" in payload:
                self.conf_slider.setValue(round(float(payload["conf_threshold"]) * 100))
            if "anomaly_threshold" in payload:
                self.anom_slider.setValue(round(float(payload["anomaly_threshold"]) * 100))
            if "buffer_enabled" in payload:
                self.buffer_enabled_checkbox.setChecked(bool(payload["buffer_enabled"]))
            if "buffer_frames" in payload:
                self.buffer_frames_spin.setValue(int(payload["buffer_frames"]))
            if "performance_monitoring_enabled" in payload:
                self.performance_monitoring_checkbox.setChecked(
                    bool(payload["performance_monitoring_enabled"])
                )
            if "use_gpu" in payload:
                self.gpu_checkbox.setChecked(bool(payload["use_gpu"]))

            self._sync_save_controls()
            self.settings_feedback_label.setText(
                "Configuration importée dans l'aperçu. Cliquez sur Enregistrer pour l'appliquer."
            )
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            QMessageBox.warning(
                self,
                "Import impossible",
                f"Configuration invalide ou illisible :\\n{exc}",
            )

    def _restore_defaults(self) -> None:
        """Restaure les valeurs recommandées sans les enregistrer immédiatement."""
        answer = QMessageBox.question(
            self,
            "Restaurer les paramètres",
            "Réinitialiser les réglages affichés aux valeurs recommandées ? "
            "Les changements ne seront appliqués qu'après avoir cliqué sur Enregistrer.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return

        self.set_mode("fish")
        self.set_theme("dark")
        self.author_edit.setText("Vision Lab")
        self.research_institution_edit.clear()
        self.research_project_edit.clear()
        self.research_dataset_edit.clear()
        self.research_protocol_edit.clear()
        self.save_checkbox.setChecked(False)
        self.save_mode_combo.setCurrentIndex(0)
        self.folder_edit.setText("output")
        self.frame_spin.setValue(10)
        self.event_gap_spin.setValue(5)
        self.conf_slider.setValue(40)
        self.anom_slider.setValue(90)
        self.buffer_enabled_checkbox.setChecked(True)
        self.buffer_frames_spin.setValue(60)
        self.performance_monitoring_checkbox.setChecked(False)
        self.gpu_checkbox.setChecked(False)
        self._sync_save_controls()
        self.settings_feedback_label.setText(
            "Valeurs recommandées chargées. Cliquez sur Enregistrer pour les appliquer."
        )

    def _sync_save_controls(self, *_args) -> None:
        """Désactive les options de stockage lorsque la sauvegarde est coupée."""
        enabled = self.save_checkbox.isChecked()
        self.save_mode_combo.setEnabled(enabled)
        self.folder_edit.setEnabled(enabled)
        self.browse_folder_button.setEnabled(enabled)

    def _on_theme_toggled(self, checked: bool) -> None:
        """Prévisualise immédiatement le thème choisi dans cette fenêtre."""
        theme = "light" if checked else "dark"
        self.theme_toggle.setText("☀  Clair" if checked else "☾  Sombre")
        self.setStyleSheet(LIGHT_THEME if checked else DARK_THEME)
        self.ensurePolished()
        self.settings_feedback_label.setText(
            f"Aperçu du thème {theme}. Cliquez sur Enregistrer pour l'appliquer."
        )

    def set_theme(self, theme: str) -> None:
        self.theme_toggle.blockSignals(True)
        self.theme_toggle.setChecked(str(theme).lower() == "light")
        self.theme_toggle.blockSignals(False)
        self._on_theme_toggled(self.theme_toggle.isChecked())

    def set_mode(self, mode: str) -> None:
        """Affiche le mode courant sans proposer un second contrôle de sélection."""
        normalized = "waste" if str(mode).strip().lower() in {
            "waste", "dechet", "dechets", "déchets"
        } else "fish"
        self._mode_value = normalized
        self.mode_value_label.setText(
            "Déchets" if normalized == "waste" else "Poissons"
        )


    # ------------------------------------------------------------------
    # Initialisation des paramètres
    # ------------------------------------------------------------------
    def _init_values(self, parent):
        """Initialise les widgets depuis parent.app_settings."""

        if not parent or not hasattr(parent, "app_settings"):
            self.set_mode("fish")
            self.set_theme("dark")
            self.frame_spin.setValue(10)
            self.event_gap_spin.setValue(5)
            self.conf_slider.setValue(40)
            self.anom_slider.setValue(90)
            self.buffer_enabled_checkbox.setChecked(True)
            self.buffer_frames_spin.setValue(60)
            self._sync_save_controls()
            return

        settings = parent.app_settings

        self.frame_spin.setValue(
            int(settings.get("frame_interval", 10))
        )
        self.event_gap_spin.setValue(int(settings.get("event_gap_frames", 5)))
        self.conf_slider.setValue(
            int(settings.get("conf_threshold", 0.4) * 100)
        )
        self.anom_slider.setValue(
            int(settings.get("anomaly_threshold", 0.9) * 100)
        )

        self.set_mode(settings.get("mode", "fish"))
        self.set_theme(settings.get("theme", "dark"))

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
        self._sync_save_controls()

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
            self.storage_info_label.setText(
                "Dossier modifié. Vérifiez l'espace disque ou ouvrez le dossier."
            )

    def _resolved_output_directory(self) -> Path:
        """Retourne le chemin de sortie saisi, sans créer de dossier."""
        raw_path = self.folder_edit.text().strip()
        return Path(raw_path).expanduser() if raw_path else Path("output")

    def _open_output_folder(self) -> None:
        """Ouvre le dossier de sortie existant dans l'explorateur système."""
        path = self._resolved_output_directory()
        if not path.is_dir():
            QMessageBox.information(
                self,
                "Dossier indisponible",
                f"Le dossier n'existe pas encore :\n{path}\n\n"
                "Choisissez un dossier existant ou lancez une analyse pour créer la sortie.",
            )
            return

        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.resolve()))):
            QMessageBox.warning(
                self,
                "Ouverture impossible",
                f"Impossible d'ouvrir le dossier :\n{path}",
            )

    def _check_output_storage(self) -> None:
        """Affiche l'espace libre du volume de sortie sans modifier les fichiers."""
        path = self._resolved_output_directory()
        probe = path if path.exists() else path.parent
        while not probe.exists() and probe != probe.parent:
            probe = probe.parent

        try:
            usage = shutil.disk_usage(str(probe.resolve()))
            free_gb = usage.free / (1024 ** 3)
            total_gb = usage.total / (1024 ** 3)
            self.storage_info_label.setText(
                f"Volume : {probe.resolve()} · "
                f"{free_gb:.1f} Go libres sur {total_gb:.1f} Go."
            )
        except OSError as exc:
            self.storage_info_label.setText(
                f"Impossible de vérifier l'espace disque : {exc}"
            )

    # ------------------------------------------------------------------
    # Gestion de l'affichage des modèles
    # ------------------------------------------------------------------
    def set_model_busy(self, busy: bool):
        """Active ou désactive les contrôles pendant une installation."""

        self.refresh_models_button.setEnabled(not busy)
        self.validate_model_button.setEnabled(not busy)
        self.install_model_button.setEnabled(not busy)
        self.activate_model_version_button.setEnabled(
            not busy
            and self.model_version_combo.count() > 0
            and self.model_version_combo.currentData() != self._active_model_version
        )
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

    def set_installed_model_versions(self, entries, pipeline="fish", active_version=None):
        """Affiche les versions complètes installées pour un pipeline."""
        pipeline_index = self.model_pipeline_combo.findData(pipeline)
        if pipeline_index >= 0:
            self.model_pipeline_combo.blockSignals(True)
            self.model_pipeline_combo.setCurrentIndex(pipeline_index)
            self.model_pipeline_combo.blockSignals(False)

        self._active_model_version = active_version
        self.model_version_combo.blockSignals(True)
        self.model_version_combo.clear()
        self.model_version_combo.addItem(
            "Modèle intégré · fourni avec Vision Lab",
            None,
        )
        valid_entries = [
            item for item in (entries or [])
            if item.get("pipeline") == pipeline
            and item.get("installed")
            and not item.get("error")
        ]
        for item in valid_entries:
            label = f"{item.get('name') or item.get('version')} · {item.get('version')}"
            self.model_version_combo.addItem(label, item.get("version"))

        active_index = self.model_version_combo.findData(active_version)
        if active_index >= 0:
            self.model_version_combo.setCurrentIndex(active_index)
        self.model_version_combo.blockSignals(False)
        self._update_activate_model_version_state()
        if not valid_entries:
            self.model_version_status_label.setText(
                "Aucune version supplémentaire installée. Le modèle intégré est disponible."
            )
        elif active_version:
            self.model_version_status_label.setText(
                f"Version active : {active_version}. Les autres versions restent disponibles."
            )
        else:
            self.model_version_status_label.setText(
                "Aucune version téléchargée n'est activée : Vision Lab utilise son modèle intégré."
            )

    def _update_activate_model_version_state(self, *_args):
        self.activate_model_version_button.setEnabled(
            self.model_version_combo.count() > 0
            and self.model_version_combo.currentData() != self._active_model_version
        )

    def selected_model_version(self):
        return self.model_version_combo.currentData()

    def selected_model_pipeline(self):
        return self.model_pipeline_combo.currentData()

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
        """Arrête proprement les opérations réseau avant de fermer la fenêtre."""
        download_worker = self._model_download_worker
        if download_worker is not None and download_worker.isRunning():
            download_worker.cancel()
            if not download_worker.wait(30000):
                event.ignore()
                return

        for worker in (self._release_worker, self._hardware_worker):
            if worker is not None and worker.isRunning():
                if not worker.wait(16000):
                    event.ignore()
                    return
        super().closeEvent(event)

    # ------------------------------------------------------------------
    # Accesseurs des paramètres
    # ------------------------------------------------------------------
    def get_theme(self):
        return "light" if self.theme_toggle.isChecked() else "dark"

    def get_mode(self):
        return self._mode_value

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

    def get_research_metadata(self):
        return {
            "institution": self.research_institution_edit.text().strip(),
            "project": self.research_project_edit.text().strip(),
            "dataset": self.research_dataset_edit.text().strip(),
            "protocol": self.research_protocol_edit.text().strip(),
        }

    def get_buffer_enabled(self):
        return self.buffer_enabled_checkbox.isChecked()

    def get_buffer_frames(self):
        return self.buffer_frames_spin.value()

    def get_performance_monitoring_enabled(self):
        return self.performance_monitoring_checkbox.isChecked()
