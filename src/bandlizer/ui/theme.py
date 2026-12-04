"""Obsidian Studio dark theme for Bandlizer."""

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

STYLESHEET = """
/* ===== Base ===== */
QMainWindow, QDialog {
    background: #0f1117;
    color: #e8ecf4;
}
QWidget {
    color: #e8ecf4;
    font-family: "Segoe UI", "Inter", -apple-system, sans-serif;
}
QLabel {
    background: transparent;
}
QScrollArea {
    background: transparent;
    border: none;
}
QScrollArea > QWidget > QWidget {
    background: transparent;
}

/* ===== Menu Bar & Menus ===== */
QMenuBar {
    background: #0b0d12;
    color: #9ba3b8;
    border-bottom: 1px solid #1c202c;
    padding: 2px 8px;
    font-size: 12px;
}
QMenuBar::item {
    background: transparent;
    padding: 5px 10px;
    border-radius: 5px;
}
QMenuBar::item:selected {
    background: #1c202c;
    color: #ffffff;
}
QMenu {
    background: #161922;
    border: 1px solid #2a3040;
    border-radius: 8px;
    padding: 6px;
}
QMenu::item {
    padding: 7px 24px 7px 14px;
    border-radius: 5px;
    color: #e8ecf4;
}
QMenu::item:selected {
    background: #6366f1;
    color: #ffffff;
}
QMenu::item:disabled {
    color: #555c6e;
}
QMenu::separator {
    height: 1px;
    background: #232836;
    margin: 5px 8px;
}

/* ===== Status Bar ===== */
QStatusBar {
    background: #0b0d12;
    color: #7d859a;
    border-top: 1px solid #1c202c;
    font-size: 12px;
    padding: 2px 10px;
}

/* ===== Top Header Bar ===== */
#HeaderBar {
    background: #13161f;
    border-bottom: 1px solid #222736;
}
#BrandButton {
    background: transparent;
    border: none;
    border-radius: 8px;
    padding: 4px 10px;
    color: #ffffff;
    font-size: 15px;
    font-weight: 700;
    letter-spacing: 0.3px;
}
#BrandButton:hover {
    background: #1c202c;
}

/* Segmented Home / Mixer toggle */
#NavGroup {
    background: #0b0d12;
    border: 1px solid #222736;
    border-radius: 8px;
}
QPushButton#NavTab {
    background: transparent;
    color: #8b93a7;
    border: none;
    border-radius: 6px;
    padding: 5px 14px;
    font-size: 12px;
    font-weight: 600;
}
QPushButton#NavTab:hover {
    color: #e8ecf4;
}
QPushButton#NavTab:checked {
    background: #232838;
    color: #ffffff;
}
QPushButton#NavTab:disabled {
    color: #444b5c;
}

/* ===== Buttons ===== */
QPushButton {
    background: #1d2230;
    color: #e8ecf4;
    border: 1px solid #2c3347;
    border-radius: 8px;
    padding: 7px 14px;
    font-size: 12px;
    font-weight: 600;
}
QPushButton:hover {
    background: #252b3d;
    border-color: #3a435c;
}
QPushButton:pressed {
    background: #181c28;
}
QPushButton:disabled {
    background: #161922;
    border-color: #1f2330;
    color: #4f5669;
}

QPushButton#PrimaryButton {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6366f1, stop:1 #7c3aed);
    color: #ffffff;
    border: none;
    border-radius: 8px;
    padding: 8px 18px;
    font-weight: 600;
}
QPushButton#PrimaryButton:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #7477f5, stop:1 #8b5cf6);
}
QPushButton#PrimaryButton:pressed {
    background: #4f46e5;
}
QPushButton#PrimaryButton:disabled {
    background: #222634;
    color: #555c6e;
}

QPushButton#SpotifyButton {
    background: #1db954;
    color: #0b0d12;
    border: none;
    border-radius: 8px;
    padding: 8px 16px;
    font-size: 12px;
    font-weight: 700;
}
QPushButton#SpotifyButton:hover {
    background: #1ed760;
}
QPushButton#SpotifyButton:pressed {
    background: #1aa34a;
}
QPushButton#SpotifyButton:disabled {
    background: #1f2b24;
    color: #55665c;
}

QPushButton#BandleButton {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #f59e0b, stop:1 #f43f5e);
    color: #ffffff;
    border: none;
    border-radius: 8px;
    padding: 8px 18px;
    font-size: 12px;
    font-weight: 700;
}
QPushButton#BandleButton:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #fbbf24, stop:1 #fb7185);
}
QPushButton#BandleButton:pressed {
    background: #d97706;
}
QPushButton#BandleButton:disabled {
    background: #2b2320;
    color: #665855;
}

QPushButton#DangerGhostButton {
    background: #221419;
    border: 1px solid #4a232d;
    color: #fca5a5;
    border-radius: 8px;
    padding: 7px 14px;
    font-size: 12px;
    font-weight: 600;
}
QPushButton#DangerGhostButton:hover {
    background: #2e1820;
    border-color: #ef4444;
    color: #ffffff;
}

QPushButton#PlaylistChip {
    background: #1a1f2e;
    border: 1px solid #2b3248;
    border-radius: 13px;
    color: #cbd5e1;
    font-size: 11px;
    font-weight: 600;
    padding: 4px 12px;
}
QPushButton#PlaylistChip:hover {
    background: #232a3e;
    border-color: #f59e0b;
    color: #ffffff;
}

QPushButton#GhostButton {
    background: transparent;
    border: 1px solid #262c3d;
    color: #a9b2c7;
    border-radius: 7px;
    padding: 5px 12px;
    font-size: 12px;
}
QPushButton#GhostButton:hover {
    background: #1c202c;
    color: #ffffff;
    border-color: #3a435c;
}

QPushButton#PlayButton {
    background: #6366f1;
    color: #ffffff;
    border: none;
    border-radius: 18px;
    font-size: 13px;
    font-weight: 700;
    padding: 0 18px;
}
QPushButton#PlayButton:hover {
    background: #7477f5;
}
QPushButton#PlayButton:pressed {
    background: #4f46e5;
}
QPushButton#PlayButton:disabled {
    background: #222634;
    color: #555c6e;
}

QPushButton#TransportIcon {
    background: #1a1e2a;
    border: 1px solid #272d3e;
    border-radius: 15px;
    color: #c5cde0;
    font-size: 12px;
    font-weight: 600;
    padding: 0;
}
QPushButton#TransportIcon:hover {
    background: #252b3d;
    color: #ffffff;
    border-color: #3a435c;
}
QPushButton#TransportIcon:disabled {
    background: #141720;
    border-color: #1d212e;
    color: #464d5f;
}

/* Mute / Solo */
QPushButton#MuteButton, QPushButton#SoloButton {
    background: #10131a;
    border: 1px solid #282e3f;
    border-radius: 6px;
    color: #8b93a7;
    font-weight: 700;
    font-size: 11px;
    padding: 0;
}
QPushButton#MuteButton:hover, QPushButton#SoloButton:hover {
    border-color: #424b63;
    color: #ffffff;
}
QPushButton#MuteButton:checked {
    background: #ef4444;
    border-color: #f87171;
    color: #ffffff;
}
QPushButton#SoloButton:hover {
    border-color: #f59e0b;
    color: #fbbf24;
}
QPushButton#SoloButton:pressed {
    background: #f59e0b;
    border-color: #fbbf24;
    color: #0f1117;
}

/* ===== ComboBox ===== */
QComboBox {
    background: #1a1e2a;
    color: #e8ecf4;
    border: 1px solid #2a3042;
    border-radius: 7px;
    padding: 5px 28px 5px 10px;
    font-size: 12px;
    min-height: 20px;
}
QComboBox:hover {
    border-color: #3f4863;
    background: #202536;
}
QComboBox:disabled {
    background: #141720;
    color: #555c6e;
    border-color: #1e222f;
}
QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 24px;
    border-left: none;
}
QComboBox QAbstractItemView {
    background: #161922;
    border: 1px solid #2e3548;
    border-radius: 8px;
    selection-background-color: #6366f1;
    selection-color: #ffffff;
    outline: none;
    padding: 4px;
}

/* ===== Sliders ===== */
QSlider::groove:horizontal {
    height: 5px;
    background: #252b3b;
    border-radius: 2px;
}
QSlider::sub-page:horizontal {
    background: #6366f1;
    border-radius: 2px;
}
QSlider::handle:horizontal {
    background: #f1f5f9;
    border: 2px solid #6366f1;
    width: 10px;
    height: 10px;
    margin: -5px 0;
    border-radius: 7px;
}
QSlider::handle:horizontal:hover {
    background: #ffffff;
    border: 2px solid #818cf8;
    width: 12px;
    height: 12px;
    margin: -6px 0;
    border-radius: 8px;
}
QSlider::handle:horizontal:disabled {
    background: #404656;
    border-color: #2c3140;
}
QSlider::sub-page:horizontal:disabled {
    background: #2c3140;
}

/* ===== Track Strip & Mixer ===== */
#TrackStrip {
    background: #161922;
    border: 1px solid #222736;
    border-radius: 10px;
}
#TrackStrip:hover {
    border-color: #2f364a;
    background: #181c26;
}
#MixerHeader {
    background: transparent;
}
#TitleLabel {
    font-size: 16px;
    font-weight: 700;
    color: #ffffff;
}
#MetaBadge {
    background: #1a1f2e;
    border: 1px solid #283044;
    border-radius: 10px;
    color: #9ba4bc;
    font-size: 11px;
    font-weight: 600;
    padding: 3px 10px;
}
#TransportDock {
    background: #13161f;
    border-top: 1px solid #222736;
}
#TimeLabel {
    color: #a9b2c7;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 12px;
}

/* ===== Progress Card ===== */
#ProgressCard {
    background: #161922;
    border: 1px solid #252b3b;
    border-radius: 14px;
}
QProgressBar {
    background: #0b0d12;
    border: 1px solid #222736;
    border-radius: 6px;
    min-height: 12px;
    max-height: 12px;
    text-align: center;
    color: transparent;
}
QProgressBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6366f1, stop:1 #a855f7);
    border-radius: 5px;
}

/* ===== Landing Page ===== */
#DropCard {
    background: #141822;
    border: 2px dashed #2e354a;
    border-radius: 16px;
}
#DropCard[dragActive="true"] {
    background: #1a1f33;
    border: 2px dashed #6366f1;
}
#ResumeBanner {
    background: #191d2e;
    border: 1px solid #323a5c;
    border-radius: 12px;
}
#RecentCard {
    background: #161922;
    border: 1px solid #222736;
    border-radius: 11px;
}
#RecentCard:hover {
    background: #1c202e;
    border-color: #4c5280;
}
#FeatureCard {
    background: #13161f;
    border: 1px solid #1f2433;
    border-radius: 12px;
}
#BandleLauncherCard {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #181a27, stop:1 #1b1724);
    border: 1px solid #352b44;
    border-radius: 14px;
}
#BandleCard {
    background: #161922;
    border: 1px solid #222736;
    border-radius: 12px;
}
#RevealCard {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #161e2e, stop:1 #1c192b);
    border: 1px solid #374166;
    border-radius: 14px;
}
QListWidget#GuessList {
    background: #10131a;
    border: 1px solid #2e364d;
    border-radius: 8px;
    outline: none;
    padding: 4px;
    font-size: 12px;
}
QListWidget#GuessList::item {
    padding: 7px 10px;
    border-radius: 6px;
    color: #e2e8f0;
}
QListWidget#GuessList::item:selected, QListWidget#GuessList::item:hover {
    background: #6366f1;
    color: #ffffff;
}
#SectionTitle {
    font-size: 12px;
    font-weight: 700;
    color: #7d859a;
    letter-spacing: 0.8px;
}

/* ===== Scrollbar ===== */
QScrollBar:vertical {
    background: transparent;
    width: 8px;
    margin: 2px;
}
QScrollBar::handle:vertical {
    background: #2a3042;
    border-radius: 4px;
    min-height: 28px;
}
QScrollBar::handle:vertical:hover {
    background: #3d465f;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: none;
    height: 0;
}

/* ===== Dialog inputs ===== */
QLineEdit {
    background: #0b0d12;
    border: 1px solid #2a3042;
    border-radius: 7px;
    padding: 6px 10px;
    color: #e8ecf4;
}
QLineEdit:focus {
    border-color: #6366f1;
}
QGroupBox {
    border: 1px solid #232836;
    border-radius: 10px;
    margin-top: 12px;
    padding-top: 12px;
    font-weight: 600;
    color: #a9b2c7;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 6px;
}
"""


def apply_dark_theme(app: QApplication) -> None:
    font = QFont("Segoe UI", 10)
    app.setFont(font)

    pal = QPalette()
    base = QColor("#0b0d12")
    window = QColor("#0f1117")
    text = QColor("#e8ecf4")
    pal.setColor(QPalette.ColorRole.Window, window)
    pal.setColor(QPalette.ColorRole.WindowText, text)
    pal.setColor(QPalette.ColorRole.Base, base)
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor("#161922"))
    pal.setColor(QPalette.ColorRole.ToolTipBase, QColor("#1a1e2a"))
    pal.setColor(QPalette.ColorRole.ToolTipText, text)
    pal.setColor(QPalette.ColorRole.Text, text)
    pal.setColor(QPalette.ColorRole.Button, QColor("#1d2230"))
    pal.setColor(QPalette.ColorRole.ButtonText, text)
    pal.setColor(QPalette.ColorRole.Highlight, QColor("#6366f1"))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor("#4f5669"))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, QColor("#4f5669"))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor("#4f5669"))
    app.setPalette(pal)
    app.setStyleSheet(STYLESHEET)
