"""Dark Fusion theme."""

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

STYLESHEET = """
#TrackStrip { background: #24262c; border: 1px solid #33363e; border-radius: 6px; }
#TitleLabel { font-size: 15px; padding: 4px 2px; }
#DropZone { border: 2px dashed #4a4f59; border-radius: 12px; color: #e8eaed; margin: 20px; }
#PlayButton { font-weight: 600; padding: 6px; background: #1a73e8; color: white;
              border: none; border-radius: 4px; }
#PlayButton:hover { background: #2b7de9; }
#PlayButton:disabled { background: #3a3d45; color: #80868b; }
QPushButton#MuteButton:checked { background: #e53935; color: white; font-weight: 700; }
QPushButton#SoloButton:checked { background: #fbc02d; color: black; font-weight: 700; }
QProgressBar { min-height: 20px; border-radius: 4px; text-align: center; }
"""


def apply_dark_theme(app: QApplication) -> None:
    pal = QPalette()
    base = QColor(28, 29, 34)
    window = QColor(36, 38, 44)
    text = QColor(232, 234, 237)
    pal.setColor(QPalette.ColorRole.Window, window)
    pal.setColor(QPalette.ColorRole.WindowText, text)
    pal.setColor(QPalette.ColorRole.Base, base)
    pal.setColor(QPalette.ColorRole.AlternateBase, window)
    pal.setColor(QPalette.ColorRole.ToolTipBase, window)
    pal.setColor(QPalette.ColorRole.ToolTipText, text)
    pal.setColor(QPalette.ColorRole.Text, text)
    pal.setColor(QPalette.ColorRole.Button, QColor(48, 51, 58))
    pal.setColor(QPalette.ColorRole.ButtonText, text)
    pal.setColor(QPalette.ColorRole.Highlight, QColor(66, 133, 244))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor(255, 255, 255))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(120, 120, 120))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, QColor(120, 120, 120))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(120, 120, 120))
    app.setPalette(pal)
    app.setStyleSheet(STYLESHEET)
