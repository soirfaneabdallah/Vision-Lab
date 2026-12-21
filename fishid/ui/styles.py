"""Design system FishID — thèmes sombre et clair cohérents."""

DARK_THEME = r"""
* { font-family: 'Inter', 'Segoe UI', sans-serif; font-size: 12px; }
QMainWindow, QWidget { background: #0B1120; color: #E5EDF8; }
QMainWindow { border: 1px solid #263449; }
QWidget#centralWidget, QWidget#viewerWidget { background: #080E19; }
QFrame, QGroupBox { border: 0; }
QFrame#headerProf, QFrame#summaryCard, QFrame#treeContainer, QFrame#actionsBar,
QWidget#detectionsPanel, QFrame#rightPanel {
  background: #111C2E; border: 1px solid #26364D; border-radius: 12px;
}
QLabel { color: #DCE6F4; background: transparent; }
QLabel#headerTitle { color: #F4F8FF; font-size: 21px; font-weight: 750; }
QLabel#headerSubtitle, QLabel#summaryText { color: #91A4BD; font-size: 12px; }
QLabel#summaryTitle, QLabel#treeTitle, QLabel#detectionTitle { color: #8CB8FF; font-size: 14px; font-weight: 700; }
QLabel#statValue { color: #8CB8FF; font-size: 22px; font-weight: 750; }
QFrame#statCard, QFrame#indicatorTile, QFrame#diversityCard { background: #17263B; border: 1px solid #2B405B; border-radius: 10px; }
QMenuBar { background: #0D1727; color: #B9C8DC; border-bottom: 1px solid #26364D; padding: 5px 8px; }
QMenuBar::item { padding: 7px 11px; border-radius: 6px; }
QMenuBar::item:selected, QMenu::item:selected { background: #203A5B; color: #FFFFFF; }
QMenu { background: #142238; color: #E5EDF8; border: 1px solid #30445F; padding: 6px; }
QMenu::item { padding: 7px 24px; border-radius: 5px; }
QPushButton, QToolButton { background: #1A2B43; color: #DCE8F8; border: 1px solid #344B68; border-radius: 8px; padding: 8px 13px; font-weight: 600; }
QPushButton:hover, QToolButton:hover { background: #244365; border-color: #6099D8; }
QPushButton:pressed, QToolButton:pressed { background: #14263D; }
QPushButton:disabled, QToolButton:disabled { color: #61738A; background: #111B2A; border-color: #263449; }
QPushButton#btnExportProf, QPushButton#exportButton { background: #2463A6; color: #FFFFFF; border: 1px solid #3D82C8; }
QPushButton#btnExportProf:hover, QPushButton#exportButton:hover { background: #2E78C4; }
QPushButton#btnClearProf, QPushButton#clearButton { background: #3B2430; color: #FFC4D0; border: 1px solid #754052; }
QPushButton#stopButton { background: #7F2937; color: #FFFFFF; border-color: #A94455; }
QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {
  background: #0B1525; color: #E5EDF8; border: 1px solid #30445F; border-radius: 7px; padding: 7px 9px; selection-background-color: #2B659F;
}
QComboBox::drop-down { border: 0; width: 24px; }
QComboBox QAbstractItemView { background: #142238; color: #E5EDF8; selection-background-color: #28527D; border: 1px solid #30445F; }
QTreeWidget, QTableWidget, QListWidget { background: #0C1626; alternate-background-color: #111F32; color: #DCE6F4; border: 1px solid #263B55; border-radius: 8px; gridline-color: #24364C; outline: 0; }
QTreeWidget::item, QTableWidget::item, QListWidget::item { min-height: 30px; padding: 4px 6px; }
QTreeWidget::item:selected, QTableWidget::item:selected, QListWidget::item:selected { background: #244A70; color: #FFFFFF; }
QHeaderView::section { background: #172941; color: #AFC6E2; border: 0; border-bottom: 1px solid #30445F; padding: 8px; font-weight: 700; }
QSlider::groove:horizontal { height: 5px; background: #263A54; border-radius: 2px; }
QSlider::sub-page:horizontal { background: #4B9BE8; border-radius: 2px; }
QSlider::handle:horizontal { background: #DCEEFF; border: 2px solid #438DD1; width: 14px; margin: -6px 0; border-radius: 8px; }
QProgressBar { background: #17263B; border: 1px solid #30445F; border-radius: 5px; color: #EAF3FF; text-align: center; min-height: 9px; }
QProgressBar::chunk { background: #3987CF; border-radius: 4px; }
QStatusBar { background: #0D1727; color: #9FB2CB; border-top: 1px solid #26364D; }
QStatusBar::item { border: 0; }
QScrollBar:vertical { background: #0D1727; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: #344B68; min-height: 25px; border-radius: 5px; }
QScrollBar::handle:vertical:hover { background: #52769D; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QToolTip { background: #172941; color: #F2F7FF; border: 1px solid #45617F; padding: 6px 8px; border-radius: 5px; }
QDialog { background: #101B2C; color: #E5EDF8; }
QSplitter::handle { background: #26364D; width: 2px; }
QSplitter::handle:hover { background: #4B9BE8; }
#titleBar { background: #0D1727; border-bottom: 1px solid #26364D; }
#titleLabel { color: #F0F5FC; font-size: 14px; font-weight: 700; }
#titleSubLabel { color: #7FADE0; font-size: 11px; }
#windowMinButton, #windowMaxButton, #windowCloseButton { background: transparent; border: 0; padding: 5px 10px; }
#windowCloseButton:hover { background: #A83245; color: white; }
"""

LIGHT_THEME = r"""
* { font-family: 'Inter', 'Segoe UI', sans-serif; font-size: 12px; }
QMainWindow, QWidget { background: #F3F6FA; color: #1D2B3D; }
QMainWindow { border: 1px solid #D8E1EC; }
QWidget#centralWidget, QWidget#viewerWidget { background: #E9EFF6; }
QFrame, QGroupBox { border: 0; }
QFrame#headerProf, QFrame#summaryCard, QFrame#treeContainer, QFrame#actionsBar,
QWidget#detectionsPanel, QFrame#rightPanel { background: #FFFFFF; border: 1px solid #D8E1EC; border-radius: 12px; }
QLabel { color: #26384D; background: transparent; }
QLabel#headerTitle { color: #14263C; font-size: 21px; font-weight: 750; }
QLabel#headerSubtitle, QLabel#summaryText { color: #64768C; font-size: 12px; }
QLabel#summaryTitle, QLabel#treeTitle, QLabel#detectionTitle { color: #2463A6; font-size: 14px; font-weight: 700; }
QLabel#statValue { color: #2463A6; font-size: 22px; font-weight: 750; }
QFrame#statCard, QFrame#indicatorTile, QFrame#diversityCard { background: #F2F6FB; border: 1px solid #DCE5EF; border-radius: 10px; }
QMenuBar { background: #FFFFFF; color: #40536A; border-bottom: 1px solid #DCE5EF; padding: 5px 8px; }
QMenuBar::item { padding: 7px 11px; border-radius: 6px; }
QMenuBar::item:selected, QMenu::item:selected { background: #E4EFFB; color: #174F86; }
QMenu { background: #FFFFFF; color: #26384D; border: 1px solid #D4DFEA; padding: 6px; }
QMenu::item { padding: 7px 24px; border-radius: 5px; }
QPushButton, QToolButton { background: #F7FAFD; color: #29415C; border: 1px solid #CCD8E5; border-radius: 8px; padding: 8px 13px; font-weight: 600; }
QPushButton:hover, QToolButton:hover { background: #EAF3FC; border-color: #77A8D8; }
QPushButton:pressed, QToolButton:pressed { background: #DCEAF8; }
QPushButton:disabled, QToolButton:disabled { color: #9AA8B7; background: #F0F3F6; border-color: #E1E7ED; }
QPushButton#btnExportProf, QPushButton#exportButton { background: #2463A6; color: #FFFFFF; border: 1px solid #2463A6; }
QPushButton#btnExportProf:hover, QPushButton#exportButton:hover { background: #347CC1; }
QPushButton#btnClearProf, QPushButton#clearButton { background: #FFF2F3; color: #A52E43; border: 1px solid #F0C9D0; }
QPushButton#stopButton { background: #B83246; color: #FFFFFF; border-color: #B83246; }
QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox { background: #FFFFFF; color: #26384D; border: 1px solid #CCD8E5; border-radius: 7px; padding: 7px 9px; selection-background-color: #B8D7F5; }
QComboBox::drop-down { border: 0; width: 24px; }
QComboBox QAbstractItemView { background: #FFFFFF; color: #26384D; selection-background-color: #E4EFFB; border: 1px solid #CCD8E5; }
QTreeWidget, QTableWidget, QListWidget { background: #FFFFFF; alternate-background-color: #F6F9FC; color: #26384D; border: 1px solid #D8E1EC; border-radius: 8px; gridline-color: #E7EDF3; outline: 0; }
QTreeWidget::item, QTableWidget::item, QListWidget::item { min-height: 30px; padding: 4px 6px; }
QTreeWidget::item:selected, QTableWidget::item:selected, QListWidget::item:selected { background: #DCEBFA; color: #174F86; }
QHeaderView::section { background: #EDF3F9; color: #435A73; border: 0; border-bottom: 1px solid #D8E1EC; padding: 8px; font-weight: 700; }
QSlider::groove:horizontal { height: 5px; background: #D6E0EA; border-radius: 2px; }
QSlider::sub-page:horizontal { background: #347CC1; border-radius: 2px; }
QSlider::handle:horizontal { background: #FFFFFF; border: 2px solid #347CC1; width: 14px; margin: -6px 0; border-radius: 8px; }
QProgressBar { background: #E7EDF4; border: 1px solid #D1DCE8; border-radius: 5px; color: #26384D; text-align: center; min-height: 9px; }
QProgressBar::chunk { background: #347CC1; border-radius: 4px; }
QStatusBar { background: #FFFFFF; color: #60748A; border-top: 1px solid #DCE5EF; }
QStatusBar::item { border: 0; }
QScrollBar:vertical { background: #F3F6FA; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: #C3D0DE; min-height: 25px; border-radius: 5px; }
QScrollBar::handle:vertical:hover { background: #9EB2C7; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QToolTip { background: #FFFFFF; color: #26384D; border: 1px solid #CCD8E5; padding: 6px 8px; border-radius: 5px; }
QDialog { background: #F3F6FA; color: #26384D; }
QSplitter::handle { background: #D8E1EC; width: 2px; }
QSplitter::handle:hover { background: #347CC1; }
#titleBar { background: #FFFFFF; border-bottom: 1px solid #DCE5EF; }
#titleLabel { color: #1D2B3D; font-size: 14px; font-weight: 700; }
#titleSubLabel { color: #347CC1; font-size: 11px; }
#windowMinButton, #windowMaxButton, #windowCloseButton { background: transparent; border: 0; padding: 5px 10px; }
#windowCloseButton:hover { background: #FCE4E8; color: #A52E43; }
"""
