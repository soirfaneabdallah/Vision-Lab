"""Thèmes sombre et clair générés à partir d'une seule feuille de style."""
from string import Template

_QSS = Template("""
QWidget{background:$bg;color:$text;font-family:"Segoe UI","Inter",sans-serif;font-size:13px}
QLabel{background:transparent}
#sidebar{background:$side;border-right:1px solid $line}
#brand{font-size:20px;font-weight:700;padding:6px 8px}
#muted{color:$muted}
#title{font-size:22px;font-weight:600}
#topbar{border-bottom:1px solid $line}
#nav{text-align:left;padding:10px 12px;border:0;border-radius:8px;background:transparent;color:$muted}
#nav:hover{background:$card;color:$text}
#nav:checked{background:$accent;color:white;font-weight:600}
#card{background:$card;border:1px solid $line;border-radius:12px}
#kpi{font-size:34px;font-weight:700;color:$accent}
#primary{background:$accent;color:white;border:0;font-weight:600;padding:10px 22px}
#controlBar{background:$side;border-top:1px solid $line}
#controlButton{background:$card;border:1px solid $line;border-radius:10px;padding:0}
#controlButton:hover{border-color:$accent;background:$bg}
#controlButton:pressed{background:$line}
#controlButton[primary="true"]{border:2px solid $accent}
#controlButton::menu-indicator{width:0;image:none}
#separator{background:$line}
QSlider{background:transparent}
QSlider::groove:horizontal{height:6px;background:$line;border-radius:3px}
QSlider::sub-page:horizontal{background:$accent;border-radius:3px}
QSlider::handle:horizontal{width:14px;margin:-5px 0;background:$accent;border:2px solid $side;border-radius:8px}
#timeLabel,#timeLabel:disabled{color:$text;background:$card;border:1px solid $line;border-radius:8px;padding:6px 10px;font-family:"Consolas",monospace}
QScrollBar:vertical{background:transparent;width:10px}
QScrollBar::handle:vertical{background:$line;border-radius:5px;min-height:30px}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0}
QPushButton{background:$card;border:1px solid $line;border-radius:8px;padding:7px 14px}
QPushButton:hover{border-color:$accent}
QPushButton:disabled{color:$muted}
QHeaderView::section{background:$side;color:$muted;border:0;border-bottom:1px solid $line;padding:8px}
QTableWidget,QTreeWidget{background:$card;border:1px solid $line;border-radius:8px;gridline-color:$line}
QProgressBar{background:$bg;border:0;border-radius:4px;max-height:8px}
QProgressBar::chunk{background:$accent;border-radius:4px}
QMenuBar,QMenu,QStatusBar{background:$side}
QMenu::item:selected,QMenuBar::item:selected{background:$accent;color:white}
QSplitter::handle{background:$line}
QGroupBox{background:transparent;border:0;margin:0;padding:0}
QCheckBox,QSlider{background:transparent}
QGroupBox QComboBox,QGroupBox QLineEdit{background:$bg;min-height:24px}
QCheckBox{spacing:10px}
QCheckBox::indicator{width:16px;height:16px;border:1px solid $muted;border-radius:4px}
QCheckBox::indicator:checked{background:$accent;border-color:$accent}
#settingsMenu{background:$side;border:1px solid $line;border-radius:10px;padding:6px;outline:0}
#settingsMenu::item{padding:11px;border-radius:7px;color:$muted}
#settingsMenu::item:selected{background:$accent;color:white}
#section{color:#5B9BFF;font-size:15px;font-weight:600}
#tile{background:$bg;border-radius:8px}
#banner{background:#9CCBF7;border-radius:8px}
#bannerTitle{color:#0F1B2D;font-size:20px;font-weight:700}
#bannerText{color:#24405F}
#group{text-align:left;font-weight:600;background:$card;border:0;padding:10px 12px}
QComboBox,QLineEdit{background:$card;border:1px solid $line;border-radius:6px;padding:5px}
""")

DARK_THEME = _QSS.substitute(bg="#0D1420", side="#111A2B", card="#162235",
                             line="#24344D", text="#E6EDF7", muted="#8A9BB5", accent="#2F6FDB")
LIGHT_THEME = _QSS.substitute(bg="#F4F6FA", side="#FFFFFF", card="#FFFFFF",
                              line="#D9E0EB", text="#172033", muted="#5D6B84", accent="#1F5FBF")


def icon_color(theme: str) -> str:
    """Couleur des icônes de contrôle, lisible sur le fond du thème actif."""
    return "#E6EDF7" if theme == "dark" else "#172033"
