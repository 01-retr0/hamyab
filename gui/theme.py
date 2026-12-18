from pathlib import Path
from string import Template

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication

LIGHT = dict(
    bg="#f6f5f2", panel="#ffffff", line="#e3e0d9", text="#22211e", muted="#76726a",
    accent="#0f6e64", accent_text="#ffffff", hover="#efede8", pick_a="#d5ebe7",
    pick_b="#f4e5c8", common="#1d7a4d", only_a="#b8423a", only_b="#a86a0c",
    duplicate="#6b55b5")
DARK = dict(
    bg="#161718", panel="#1f2123", line="#33363a", text="#e8e6e1", muted="#98958e",
    accent="#3fb6a8", accent_text="#0c1d1b", hover="#2a2d30", pick_a="#1f403c",
    pick_b="#463a20", common="#5cc98f", only_a="#ee837a", only_b="#e2a84a",
    duplicate="#b3a0f0")

colors = dict(LIGHT)

_STYLE = Template("""
QWidget { color: $text; }
QMainWindow, #page { background: $bg; }
#topbar { background: $panel; border-bottom: 1px solid $line; }
#panel { background: $panel; border: 1px solid $line; border-radius: 4px; }
#appName { font-size: 16px; font-weight: 700; }
#heading { font-size: 15px; font-weight: 600; }
#muted { color: $muted; }
#footer:hover { color: $accent; }
#footer { color: $muted; font-size: 11px; padding: 6px; border-top: 1px solid $line; background: $panel; }
QPushButton { background: transparent; border: 1px solid $line; border-radius: 4px; padding: 6px 16px; }
QPushButton:hover { background: $hover; }
QPushButton#primary { background: $accent; color: $accent_text; border-color: $accent; font-weight: 700; }
QPushButton#filter { border: none; border-bottom: 3px solid transparent; border-radius: 0; padding: 8px 14px; color: $muted; font-weight: 600; }
QPushButton#filter:checked { border-bottom-color: $accent; color: $text; }
QPushButton#drop { border: 1px dashed $muted; background: $panel; font-size: 15px; }
QPushButton#drop:hover { border-color: $accent; }
QLineEdit { background: $panel; border: 1px solid $line; border-radius: 4px; padding: 6px 10px; }
QLineEdit:focus { border-color: $accent; }
QCheckBox::indicator { width: 14px; height: 14px; border: 1px solid $muted; border-radius: 3px; }
QCheckBox::indicator:checked { background: $accent; border-color: $accent; }
QTableView { background: $panel; border: 1px solid $line; gridline-color: $line;
             selection-background-color: $hover; selection-color: $text; }
QHeaderView, QTableCornerButton::section { background: $panel; border: none; }
QHeaderView::section { background: $panel; color: $muted; border: none; border-bottom: 1px solid $line; padding: 6px; }
""")


def apply(app: QApplication, dark: bool):
    colors.update(DARK if dark else LIGHT)
    fonts = Path(__file__).resolve().parent.parent / "assets" / "fonts"
    for file in fonts.glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(file))
    app.setStyle("Fusion")
    font = QFont("Vazirmatn")
    font.setPixelSize(13)
    app.setFont(font)
    palette = QPalette()
    for role, name in (
            (QPalette.Window, "bg"), (QPalette.Base, "panel"), (QPalette.Button, "panel"),
            (QPalette.WindowText, "text"), (QPalette.Text, "text"),
            (QPalette.ButtonText, "text"), (QPalette.Highlight, "accent"),
            (QPalette.HighlightedText, "accent_text"), (QPalette.PlaceholderText, "muted")):
        palette.setColor(role, QColor(colors[name]))
    app.setPalette(palette)
    app.setStyleSheet(_STYLE.substitute(colors))
