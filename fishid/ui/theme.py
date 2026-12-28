"""Design system centralisé de Vision Lab (thèmes sombre et clair).

Les composants utilisent des noms d'objets Qt stables ; cette feuille de style
harmonise leur apparence sans modifier leur logique métier.
"""
from string import Template


_QSS = Template(r"""
/* Base */
QWidget {
    background: $bg;
    color: $text;
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 13px;
}
QMainWindow {
    background: $bg;
    border: 1px solid $line;
}
QDialog { background: $bg; color: $text; }
QLabel { background: transparent; color: $text; }
QFrame { border: 0; }

/* Structure et navigation */
#sidebar {
    background: $side;
    border-right: 1px solid $line;
}
#brand {
    color: $text;
    font-size: 20px;
    font-weight: 750;
    padding: 7px 9px;
}
#muted, QLabel#muted {
    color: $muted;
}
#title {
    color: $text;
    font-size: 22px;
    font-weight: 700;
}
#topbar {
    background: $side;
    border-bottom: 1px solid $line;
}
#nav {
    text-align: left;
    padding: 10px 12px;
    border: 1px solid transparent;
    border-radius: 8px;
    background: transparent;
    color: $muted;
    font-weight: 600;
}
#nav:hover {
    background: $card;
    color: $text;
    border-color: $line;
}
#nav:checked {
    background: $accent;
    color: #FFFFFF;
    border-color: $accent;
    font-weight: 700;
}
#group {
    text-align: left;
    color: $text;
    font-weight: 650;
    background: transparent;
    border: 0;
    padding: 10px 12px;
}
#group:hover { background: $card; }

/* Surfaces, cartes et tableaux de bord */
#card, #tileCard, #summaryCard, #treeContainer {
    background: $card;
    border: 1px solid $line;
    border-radius: 12px;
}
#tile {
    background: $tile;
    border: 1px solid $line;
    border-radius: 10px;
}
#kpi {
    color: $accent;
    font-size: 32px;
    font-weight: 750;
}
#section {
    color: $accent;
    font-size: 14px;
    font-weight: 700;
}
#banner {
    background: $banner;
    border: 1px solid $line;
    border-radius: 12px;
}
#bannerTitle {
    color: $banner_text;
    font-size: 21px;
    font-weight: 750;
}
#bannerText { color: $banner_muted; }
#statValue {
    color: $accent;
    font-size: 22px;
    font-weight: 750;
}

/* Boutons */
QPushButton, QToolButton {
    background: $button;
    color: $text;
    border: 1px solid $line;
    border-radius: 8px;
    padding: 8px 13px;
    font-weight: 600;
}
QPushButton:hover, QToolButton:hover {
    background: $hover;
    border-color: $accent;
}
QPushButton:pressed, QToolButton:pressed {
    background: $pressed;
}
QPushButton:disabled, QToolButton:disabled {
    color: $disabled;
    background: $side;
    border-color: $line;
}
#primary, QPushButton#primary {
    background: $accent;
    color: #FFFFFF;
    border: 1px solid $accent;
    font-weight: 700;
    padding: 9px 18px;
}
#primary:hover, QPushButton#primary:hover {
    background: $accent_hover;
    border-color: $accent_hover;
}
#controlBar {
    background: $side;
    border-top: 1px solid $line;
}
#controlButton {
    background: $button;
    border: 1px solid $line;
    border-radius: 10px;
    padding: 0;
}
#controlButton:hover {
    border-color: $accent;
    background: $hover;
}
#controlButton:pressed { background: $pressed; }
#controlButton[primary="true"] { border: 2px solid $accent; }
#controlButton::menu-indicator { width: 0; image: none; }
#separator { background: $line; }

/* Champs et listes */
QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    background: $input;
    color: $text;
    border: 1px solid $line;
    border-radius: 7px;
    padding: 7px 9px;
    selection-background-color: $selection;
}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus,
QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {
    border: 1px solid $accent;
}
QComboBox::drop-down { border: 0; width: 24px; }
QComboBox QAbstractItemView {
    background: $card;
    color: $text;
    border: 1px solid $line;
    selection-background-color: $selection;
}
QCheckBox, QRadioButton { spacing: 8px; background: transparent; }
QCheckBox::indicator, QRadioButton::indicator {
    width: 16px;
    height: 16px;
    border: 1px solid $muted;
    border-radius: 4px;
    background: $input;
}
QCheckBox::indicator:checked, QRadioButton::indicator:checked {
    background: $accent;
    border-color: $accent;
}
QGroupBox {
    background: transparent;
    border: 1px solid $line;
    border-radius: 9px;
    margin-top: 12px;
    padding: 12px 8px 8px;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 5px;
    color: $accent;
    font-weight: 700;
}
#modelCenterCard {
    background: $card;
    border: 1px solid $line;
    border-radius: 11px;
    margin-top: 12px;
    padding: 13px 10px 10px;
}
#modelCenterCard::title {
    subcontrol-origin: margin;
    left: 11px;
    padding: 0 6px;
    color: $accent;
    font-weight: 700;
}
QGroupBox#modelCenterContainer {
    background: transparent;
    border: 0;
    border-radius: 0;
    margin: 0;
    padding: 0;
}
QGroupBox#modelCenterContainer::title {
    color: transparent;
    padding: 0;
    left: 0;
}
#modelDetails, #hardwareSummary, #releaseCatalog {
    background: $input;
    color: $text;
    border: 1px solid $line;
    border-radius: 9px;
    padding: 10px;
}

/* Navigation par onglets du Model Center */
QTabWidget::pane {
    background: $card;
    border: 1px solid $line;
    border-radius: 10px;
    top: -1px;
}
QTabBar::tab {
    background: $side;
    color: $muted;
    border: 1px solid $line;
    border-bottom: 0;
    padding: 10px 15px;
    margin-right: 4px;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    font-weight: 650;
}
QTabBar::tab:selected {
    background: $card;
    color: $accent;
    border-color: $accent;
}
QTabBar::tab:hover:!selected {
    background: $hover;
    color: $text;
}
#modelSearch {
    min-height: 34px;
}
#modelCenterStatus {
    color: $muted;
    padding: 4px 2px;
}
#modelLibraryCount {
    color: $muted;
    font-size: 10px;
    font-weight: 700;
    padding: 3px 2px;
}
#modelEmptyState {
    background: $tile;
    color: $muted;
    border: 1px dashed $line;
    border-radius: 8px;
    padding: 11px;
    font-size: 11px;
}

/* Model Center : espace de travail et vue d'ensemble */
#modelHero {
    background: $banner;
    border: 1px solid $line;
    border-radius: 12px;
}
#modelHeroTitle {
    color: $banner_text;
    font-size: 22px;
    font-weight: 750;
}
#modelHeroSubtitle {
    color: $banner_muted;
    font-size: 12px;
}
#modelHeroRuntimeLabel {
    color: $banner_muted;
    font-size: 10px;
    font-weight: 750;
    letter-spacing: 1px;
}
#modelHeroRuntimeValue {
    color: $banner_text;
    font-size: 16px;
    font-weight: 750;
}
#modelHeroRuntimeNote {
    color: $banner_muted;
    font-size: 10px;
}
#modelWorkspaceNav {
    background: $side;
    border: 1px solid $line;
    border-radius: 10px;
}
QPushButton#modelNavButton {
    background: transparent;
    color: $muted;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 8px 9px;
    text-align: center;
    font-size: 11px;
    font-weight: 650;
}
QPushButton#modelNavButton:hover {
    background: $hover;
    border-color: $line;
    color: $text;
}
QPushButton#modelNavButton:checked {
    background: $selection;
    border-color: $accent;
    color: $accent;
    font-weight: 750;
}
#modelMetricCard, #modelOverviewCard {
    background: $card;
    border: 1px solid $line;
    border-radius: 10px;
}
#modelMetricTitle {
    color: $muted;
    font-size: 10px;
    font-weight: 750;
}
#modelMetricValue {
    color: $accent;
    font-size: 23px;
    font-weight: 750;
}
#modelMetricCaption {
    color: $muted;
    font-size: 10px;
}
#modelOverviewTitle {
    color: $text;
    font-size: 13px;
    font-weight: 750;
}
#modelSourceName {
    color: $text;
    font-size: 11px;
    font-weight: 650;
}
#modelSourceState {
    color: $accent;
    font-size: 11px;
    font-weight: 700;
}
#modelValidationStep {
    background: $tile;
    color: $text;
    border: 1px solid $line;
    border-radius: 7px;
    padding: 8px 9px;
    font-size: 10px;
    font-weight: 700;
}

/* Espace de paramètres : hiérarchie, recherche et navigation */
#settingsHeader {
    background: $banner;
    border: 1px solid $line;
    border-radius: 13px;
}
#settingsHeaderTitle {
    color: $banner_text;
    font-size: 22px;
    font-weight: 750;
}
#settingsHeaderCaption {
    color: $banner_muted;
    font-size: 12px;
}
#settingsHeaderBadge {
    color: $banner_text;
    background: $accent;
    border: 1px solid $accent;
    border-radius: 7px;
    padding: 8px 11px;
    font-size: 9px;
    font-weight: 800;
}
#settingsSearch {
    min-height: 38px;
    padding-left: 12px;
    border-radius: 9px;
}
#settingsSearchStatus, #settingsFooter {
    color: $muted;
    font-size: 11px;
}
#settingsPageCard {
    background: $card;
    border: 1px solid $line;
    border-radius: 12px;
}
#settingsPageTitle {
    color: $text;
    font-size: 19px;
    font-weight: 750;
}
#settingsPageCaption {
    color: $muted;
    font-size: 12px;
}
#settingsScroll {
    background: transparent;
}
QPushButton#subtleButton {
    background: transparent;
    color: $muted;
    border: 1px solid $line;
    border-radius: 8px;
    padding: 8px 12px;
    font-weight: 600;
}
QPushButton#subtleButton:hover {
    background: $hover;
    color: $text;
    border-color: $accent;
}

/* Contrôle de thème dans les paramètres */
QPushButton#themeToggle {
    min-height: 38px;
    padding: 7px 14px;
    background: $button;
    color: $text;
    border: 1px solid $line;
    border-radius: 19px;
    font-weight: 700;
}
QPushButton#themeToggle:hover {
    background: $hover;
    border-color: $accent;
}
QPushButton#themeToggle:checked {
    background: $selection;
    color: $accent;
    border-color: $accent;
}

/* Navigation générale des paramètres */
QListWidget#settingsMenu {
    background: $side;
    border: 1px solid $line;
    border-radius: 10px;
    padding: 5px;
    outline: 0;
}
QListWidget#settingsMenu::item {
    color: $muted;
    background: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 10px 9px;
    margin: 2px 1px;
    min-height: 22px;
}
QListWidget#settingsMenu::item:hover {
    color: $text;
    background: $hover;
}
QListWidget#settingsMenu::item:selected {
    color: $accent;
    background: $selection;
    border-left: 3px solid $accent;
    font-weight: 750;
}


/* Centre d'aide : couleurs exclusivement issues du thème actif */
QDialog#helpDialog {
    background: $bg;
    color: $text;
}
QFrame#helpHeader {
    background: $banner;
    border: 1px solid $line;
    border-radius: 12px;
}
QLabel#helpTitle {
    color: $banner_text;
    font-size: 21px;
    font-weight: 750;
}
QLabel#helpSubtitle {
    color: $banner_muted;
}
QLabel#helpMuted, QLabel#helpSearchLabel, QLabel#helpPanelCaption {
    color: $muted;
}
QFrame#helpNavigationPanel, QFrame#helpContentPanel {
    background: $card;
    border: 1px solid $line;
    border-radius: 10px;
}
QLabel#helpSectionHeading {
    color: $text;
    font-size: 16px;
    font-weight: 750;
    padding: 2px 2px 6px 2px;
}
QListWidget#helpSectionList, QTextBrowser#helpTextBrowser {
    background: $card;
    color: $text;
    border: 0;
    selection-background-color: $selection;
    selection-color: $text;
}
QListWidget#helpSectionList { outline: 0; }
QListWidget#helpSectionList::item {
    color: $muted;
    padding: 8px 9px;
    margin: 2px 0;
    border-radius: 6px;
}
QListWidget#helpSectionList::item:hover {
    background: $hover;
    color: $text;
}
QListWidget#helpSectionList::item:selected {
    background: $selection;
    color: $accent;
    border-left: 3px solid $accent;
    font-weight: 700;
}
QTextBrowser#helpTextBrowser {
    padding: 7px;
    selection-background-color: $selection;
    selection-color: $text;
}
QTextBrowser#helpTextBrowser a { color: $accent; }
QLineEdit#helpSearchEdit {
    min-height: 36px;
    padding: 4px 10px;
}
QPushButton#helpSearchButton {
    min-height: 36px;
    padding: 4px 13px;
    background: $button;
    color: $text;
    border: 1px solid $line;
    border-radius: 8px;
}
QPushButton#helpSearchButton:hover {
    background: $hover;
    border-color: $accent;
}
/* Dialogues natifs : boutons compacts et proportionnés */
QDialogButtonBox QPushButton,
QMessageBox QPushButton,
QProgressDialog QPushButton {
    min-width: 68px;
    max-width: 150px;
    min-height: 27px;
    max-height: 31px;
    padding: 4px 10px;
    font-size: 12px;
    border-radius: 6px;
}
QDialogButtonBox QPushButton {
    margin: 2px 3px;
}

/* Tables et arbres */
QTableWidget, QTreeWidget, QListWidget {
    background: $card;
    alternate-background-color: $row_alt;
    color: $text;
    border: 1px solid $line;
    border-radius: 9px;
    gridline-color: $line;
    outline: 0;
}
QTableWidget::item, QTreeWidget::item, QListWidget::item {
    padding: 5px 7px;
    min-height: 28px;
}
QTableWidget::item:selected, QTreeWidget::item:selected,
QListWidget::item:selected {
    background: $selection;
    color: $text;
}
QHeaderView::section {
    background: $side;
    color: $muted;
    border: 0;
    border-bottom: 1px solid $line;
    padding: 9px 8px;
    font-weight: 700;
}

/* Lecteur vidéo et correction des prédictions */
#viewerToolbar {
    background: $side;
    border-top: 1px solid $line;
}
#annotationCorrectionPanel {
    background: $card;
    border-top: 1px solid $line;
}
#annotationSelectionInfo, #annotationEditorLabel {
    color: $muted;
    font-size: 11px;
    font-weight: 650;
}
QToolButton#viewerControlButton {
    min-height: 32px;
    padding: 5px 7px;
}
QToolButton#viewerControlButton:checked {
    background: $selection;
    color: $accent;
    border-color: $accent;
}

/* Lecture vidéo, curseurs et progression */
QSlider { background: transparent; }
QSlider::groove:horizontal {
    height: 6px;
    background: $line;
    border-radius: 3px;
}
QSlider::sub-page:horizontal {
    background: $accent;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    width: 14px;
    margin: -5px 0;
    background: $accent;
    border: 2px solid $side;
    border-radius: 8px;
}
#timeLabel, #timeLabel:disabled {
    color: $text;
    background: $card;
    border: 1px solid $line;
    border-radius: 8px;
    padding: 6px 10px;
    font-family: "Consolas", monospace;
}
QProgressBar {
    background: $input;
    color: $text;
    border: 1px solid $line;
    border-radius: 5px;
    text-align: center;
    min-height: 8px;
}
QProgressBar::chunk {
    background: $accent;
    border-radius: 4px;
}

/* Menus, barres et fenêtres */
QMenuBar, QStatusBar {
    background: $side;
    color: $muted;
    border-bottom: 1px solid $line;
}
QMenuBar::item { padding: 7px 10px; border-radius: 6px; }
QMenuBar::item:selected { background: $hover; color: $text; }
QMenu {
    background: $card;
    color: $text;
    border: 1px solid $line;
    padding: 5px;
}
QMenu::item { padding: 8px 24px; border-radius: 5px; }
QMenu::item:selected { background: $selection; color: $text; }
QStatusBar::item { border: 0; }
QSplitter::handle { background: $line; }
QSplitter::handle:hover { background: $accent; }
QScrollBar:vertical {
    background: transparent;
    width: 10px;
    margin: 2px;
}
QScrollBar::handle:vertical {
    background: $scroll;
    border-radius: 5px;
    min-height: 28px;
}
QScrollBar::handle:vertical:hover { background: $accent; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { background: transparent; height: 10px; }
QScrollBar::handle:horizontal {
    background: $scroll;
    border-radius: 5px;
    min-width: 28px;
}
QToolTip {
    background: $card;
    color: $text;
    border: 1px solid $line;
    padding: 6px 8px;
    border-radius: 5px;
}
#titleBar {
    background: $side;
    border-bottom: 1px solid $line;
}
#titleLabel { color: $text; font-size: 14px; font-weight: 700; }
#titleSubLabel { color: $muted; font-size: 11px; }
#windowMinButton, #windowMaxButton, #windowCloseButton {
    background: transparent;
    border: 0;
    padding: 5px 10px;
}
#windowMinButton:hover, #windowMaxButton:hover { background: $hover; }
#windowCloseButton:hover { background: #B83246; color: #FFFFFF; }
""")

DARK_THEME = _QSS.substitute(
    bg="#0B1220", side="#101A2B", card="#142238", tile="#172940",
    line="#263A55", text="#E7EEF8", muted="#91A4BD",
    accent="#3987D5", accent_hover="#4A9AE8",
    button="#192C45", hover="#203B5B", pressed="#12253D",
    disabled="#64758B", input="#0D192B", selection="#28527D",
    row_alt="#172940", scroll="#344B68",
    banner="#162E49", banner_text="#F0F6FF", banner_muted="#B8CBE2",
)
LIGHT_THEME = _QSS.substitute(
    bg="#F3F6FA", side="#FFFFFF", card="#FFFFFF", tile="#F7FAFD",
    line="#D9E2EC", text="#1C2B3D", muted="#66788E",
    accent="#2468AD", accent_hover="#347FC5",
    button="#F7FAFD", hover="#EAF2FA", pressed="#DDEAF7",
    disabled="#9AA8B7", input="#FFFFFF", selection="#D7E9FA",
    row_alt="#F5F8FB", scroll="#C1CDDA",
    banner="#E7F1FC", banner_text="#173B60", banner_muted="#526F8D",
)


def icon_color(theme: str) -> str:
    """Retourne une couleur d'icône lisible dans le thème actif."""
    return "#E7EEF8" if theme == "dark" else "#1C2B3D"
