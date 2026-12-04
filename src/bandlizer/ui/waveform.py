"""Peak waveform widget with playhead and click/drag-to-seek."""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget


class WaveformView(QWidget):
    seekRequested = Signal(float)  # fraction 0..1

    def __init__(self, color: QColor, parent=None):
        super().__init__(parent)
        self._peaks: np.ndarray | None = None
        self._color = QColor(color)
        self._progress = 0.0
        self._dimmed = False
        self.setMinimumHeight(48)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_peaks(self, peaks: np.ndarray, reference: float | None = None) -> None:
        """Set waveform peaks; ``reference`` is the shared full-scale value so that
        quiet stems look quiet relative to the others (defaults to own max)."""
        m = reference if reference else (float(peaks.max()) if peaks.size else 0.0)
        self._peaks = np.clip(peaks / m, 0.0, 1.0) if m > 0 else peaks
        self.update()

    def set_progress(self, fraction: float) -> None:
        fraction = min(max(fraction, 0.0), 1.0)
        if abs(fraction - self._progress) > 1e-4:
            self._progress = fraction
            self.update()

    def set_dimmed(self, dimmed: bool) -> None:
        if dimmed != self._dimmed:
            self._dimmed = dimmed
            self.update()

    # ----- painting ---------------------------------------------------
    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor(30, 32, 38))
        if self._peaks is not None and self._peaks.size and w > 2:
            # resample peaks to pixel columns
            idx = np.linspace(0, len(self._peaks), w + 1).astype(int)
            cols = np.maximum.reduceat(self._peaks, np.minimum(idx[:-1], len(self._peaks) - 1))
            mid = h / 2
            amp = cols * (h / 2 - 2)
            path = QPainterPath()
            path.moveTo(0, mid)
            for x, a in enumerate(amp):
                path.lineTo(x, mid - a)
            for x in range(len(amp) - 1, -1, -1):
                path.lineTo(x, mid + amp[x])
            path.closeSubpath()

            base = QColor(self._color)
            if self._dimmed:
                base.setAlpha(60)
            played = QColor(base).lighter(140)
            px = self._progress * w
            p.save()
            p.setClipRect(QRectF(0, 0, px, h))
            p.fillPath(path, played)
            p.restore()
            p.save()
            p.setClipRect(QRectF(px, 0, w - px, h))
            dim = QColor(base)
            dim.setAlpha(base.alpha() // 2 if not self._dimmed else 40)
            p.fillPath(path, dim)
            p.restore()
            p.setPen(QPen(QColor(255, 255, 255, 220), 1.5))
            p.drawLine(QPointF(px, 0), QPointF(px, h))
        p.end()

    # ----- seeking ----------------------------------------------------
    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            self._emit_seek(e.position().x())

    def mouseMoveEvent(self, e) -> None:
        if e.buttons() & Qt.MouseButton.LeftButton:
            self._emit_seek(e.position().x())

    def _emit_seek(self, x: float) -> None:
        if self.width() > 0:
            self.seekRequested.emit(min(max(x / self.width(), 0.0), 1.0))
