
# fishid/ui/settings_dialog.py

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
)
from PySide6.QtCore import Qt
from fishid.utils import add_logo_to_dialog


class SettingsDialog(QDialog):
    """Fenêtre de configuration de Vision Lab."""

    def __init__(self, parent=None):
        super().__init__(parent)

        self.setWindowTitle("Paramètres")
        self.setMinimumSize(960, 650)

        add_logo_to_dialog(self)

        self._model_items = {}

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
        models_layout = QVBoxLayout(models_group)
        models_layout.setSpacing(10)

        intro = QLabel(
            "Consultez les modèles du catalogue, vérifiez leur installation "
            "et installez ceux qui sont disponibles."
        )
        intro.setWordWrap(True)
        models_layout.addWidget(intro)

        models_body = QHBoxLayout()
        models_body.setSpacing(12)

        self.model_list = QListWidget()
        self.model_list.setMinimumWidth(240)
        self.model_list.setMaximumWidth(320)
        self.model_list.setObjectName("modelList")
        self.model_list.setToolTip(
            "Sélectionnez un modèle pour consulter ses informations."
        )
        models_body.addWidget(self.model_list)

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
        self.model_details_text.setMinimumHeight(150)
        self.model_details_text.setPlaceholderText(
            "Les informations du modèle apparaîtront ici."
        )
        details_layout.addWidget(self.model_details_text, 1)

        models_body.addWidget(details_panel, 1)
        models_layout.addLayout(models_body, 1)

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

        models_layout.addLayout(model_actions)

        self.model_progress_bar = QProgressBar()
        self.model_progress_bar.setRange(0, 100)
        self.model_progress_bar.setValue(0)
        self.model_progress_bar.setTextVisible(True)
        models_layout.addWidget(self.model_progress_bar)

        self.model_progress_label = QLabel(
            "Aucune opération en cours."
        )
        self.model_progress_label.setWordWrap(True)
        self.model_progress_label.setObjectName("muted")
        models_layout.addWidget(self.model_progress_label)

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
        self.settings_menu.setFixedWidth(200)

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

            self.settings_stack.addWidget(page)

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
        self.model_progress_label.setText(message)

    def selected_model_id(self):
        item = self.model_list.currentItem()

        if item is None:
            return None

        return item.data(Qt.UserRole)

    def set_model_entries(self, entries):
        """Remplace la liste affichée par les modèles du catalogue."""

        self.model_list.clear()
        self._model_items.clear()

        for entry in entries:
            model_id = entry.get("id") or entry.get("model_id")

            if not model_id:
                continue

            name = entry.get("name") or model_id
            status = entry.get("display_status", "")

            text = f"{name} — {status}" if status else str(name)

            item = QListWidgetItem(text)
            item.setData(Qt.UserRole, model_id)

            self.model_list.addItem(item)
            self._model_items[model_id] = item

        if self.model_list.count():
            self.model_list.setCurrentRow(0)
        else:
            self.model_name_label.setText("Aucun modèle disponible")
            self.model_status_label.setText(
                "Le catalogue ne contient aucun modèle."
            )
            self.model_details_text.clear()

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
        self.model_name_label.setText(name)
        self.model_status_label.setText(status)
        self.model_details_text.setPlainText(details)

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
