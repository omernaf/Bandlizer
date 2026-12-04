"""Official Bandlizer application icon rendered from the 4-bar stem LogoMark."""

from __future__ import annotations

import sys

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPen, QPixmap

LOGO_BARS: list[tuple[float, QColor]] = [
    (0.58, QColor("#f43f5e")),  # drums
    (0.92, QColor("#a855f7")),  # bass
    (0.74, QColor("#38bdf8")),  # other
    (0.46, QColor("#fbbf24")),  # vocals
]


def paint_logo_bars(p: QPainter, rect: QRectF) -> None:
    """Paint the 4 rounded stem bars inside ``rect``."""
    w, h = rect.width(), rect.height()
    pad = w * 0.10
    gap = w * 0.09
    bar_w = (w - 2 * pad - 3 * gap) / 4.0
    r = bar_w / 2.0
    p.setPen(Qt.PenStyle.NoPen)
    for i, (frac, color) in enumerate(LOGO_BARS):
        bh = max(bar_w, (h - 2 * pad) * frac)
        x = rect.left() + pad + i * (bar_w + gap)
        y = rect.top() + (h - bh) / 2.0
        p.setBrush(color)
        p.drawRoundedRect(QRectF(x, y, bar_w, bh), r, r)


def render_app_icon_pixmap(size: int) -> QPixmap:
    """Render the official Bandlizer icon on a rounded dark studio badge."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)

    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    # Rounded squircle/badge background so the icon stays legible on any taskbar/titlebar
    margin = max(1.0, size * 0.04)
    badge = QRectF(margin, margin, size - 2 * margin, size - 2 * margin)
    radius = size * 0.22

    bg = QLinearGradient(0, badge.top(), 0, badge.bottom())
    bg.setColorAt(0.0, QColor("#1b2030"))
    bg.setColorAt(1.0, QColor("#0f1117"))
    p.setBrush(bg)
    p.setPen(QPen(QColor("#2f374f"), max(1.0, size * 0.03)))
    p.drawRoundedRect(badge, radius, radius)

    # Inset the 4 stem bars cleanly inside the badge
    inset = size * 0.14
    inner = badge.adjusted(inset, inset, -inset, -inset)
    paint_logo_bars(p, inner)
    p.end()
    return pm


def build_app_icon() -> QIcon:
    """Build a multi-resolution QIcon for window title bar, Alt+Tab, and taskbar."""
    icon = QIcon()
    for sz in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(render_app_icon_pixmap(sz))
    return icon


def set_windows_app_id(app_id: str = "Bandlizer.Desktop.App") -> None:
    """Tell Windows to use Bandlizer's own taskbar icon instead of python.exe's."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except Exception:  # noqa: BLE001
        pass
