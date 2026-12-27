# fishid/ui/menu_bar.py
from PySide6.QtWidgets import QWidget, QVBoxLayout
from PySide6.QtGui import QAction
from fishid.ui.header_bar import HeaderBar


def create_menu_bar(parent):
    """Crée la barre de menus et retourne le widget conteneur (barre titre + menus)."""
    from PySide6.QtWidgets import QMenuBar
    menu_bar = QMenuBar(parent)
    menu_bar.setNativeMenuBar(False)

    # --- Fichier ---
    file_menu = menu_bar.addMenu("&Fichier")
    # Le chargement est déjà disponible par le bouton principal de la barre vidéo.
    # Le raccourci clavier reste actif sans ajouter une deuxième entrée visible.
    load_shortcut = QAction(parent)
    load_shortcut.setShortcut("Ctrl+O")
    load_shortcut.triggered.connect(parent._on_load_video)
    parent.addAction(load_shortcut)

    quit_action = QAction("❌ Quitter", parent)
    quit_action.triggered.connect(parent.close)
    file_menu.addAction(quit_action)

    # --- Mode ---
    mode_menu = menu_bar.addMenu("&Mode")
    fish_action = QAction("🐟 Poissons", parent)
    fish_action.triggered.connect(lambda: parent._set_mode("fish"))
    mode_menu.addAction(fish_action)
    waste_action = QAction("🗑️ Déchets", parent)
    waste_action.triggered.connect(lambda: parent._set_mode("waste"))
    mode_menu.addAction(waste_action)

    # Le démarrage et l'arrêt sont déjà visibles dans la barre de lecture.
    start_shortcut = QAction(parent)
    start_shortcut.setShortcut("F5")
    start_shortcut.triggered.connect(parent._start_processing)
    parent.addAction(start_shortcut)

    # Le thème se règle dans la section Général des paramètres.
    theme_shortcut = QAction(parent)
    theme_shortcut.setShortcut("Ctrl+T")
    theme_shortcut.triggered.connect(parent.toggle_theme)
    parent.addAction(theme_shortcut)

    # Le tableau de bord et l'analyse temporelle sont accessibles depuis
    # les commandes principales et la navigation latérale.

    # --- Journal ---
    history_menu = menu_bar.addMenu("&Journal")
    event_log_action = QAction("🧾 Journal des événements", parent)
    event_log_action.setShortcut("Ctrl+Shift+L")
    event_log_action.triggered.connect(parent._show_event_log)
    history_menu.addAction(event_log_action)

    # --- Aide ---
    help_menu = menu_bar.addMenu("&Aide")
    guide_action = QAction("📘 Guide d'utilisation", parent)
    guide_action.setShortcut("F1")
    guide_action.setStatusTip("Ouvrir le guide : interface, clic droit et raccourcis clavier")
    guide_action.triggered.connect(parent._show_user_guide)
    help_menu.addAction(guide_action)
    help_menu.addSeparator()
    about_action = QAction("ℹ️ À propos", parent)
    about_action.triggered.connect(parent._show_about)
    help_menu.addAction(about_action)

    # Conteneur (barre de titre + menu)
    container = QWidget()
    container_layout = QVBoxLayout(container)
    container_layout.setContentsMargins(0, 0, 0, 0)
    container_layout.setSpacing(0)
    container_layout.addWidget(HeaderBar(parent))
    container_layout.addWidget(menu_bar)
    parent.setMenuWidget(container)

    # Stocker la référence pour la mise à jour des icônes
    parent.header_bar = container_layout.itemAt(0).widget()