"""Peak waveform widget with playhead, hover guide, and click/drag-to-seek."""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget


class WaveformView(QWidget):
    seekRequested = Signal(float)  # fraction 0..1

    def __init__(self, color: QColor, parent=None):
        super().__init__(parent)
        self._peaks: np.ndarray | None = None
        self._color = QColor(color)
        self._progress = 0.0
        self._dimmed = False
        self._hover_x: float | None = None
        self.setMinimumHeight(58)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)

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

        # Rounded dark waveform canvas
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(0, 0, w, h), 8, 8)
        p.setClipPath(clip)
        p.fillRect(self.rect(), QColor("#0b0d12"))

        # Subtle center baseline
        mid = h / 2.0
        p.setPen(QPen(QColor(255, 255, 255, 16), 1.0))
        p.drawLine(QPointF(0, mid), QPointF(w, mid))

        if self._peaks is not None and self._peaks.size and w > 4:
            # Render crisp bar-like mirrored peaks (~2px stride)
            step = 2
            n_bars = max(1, w // step)
            idx = np.linspace(0, len(self._peaks), n_bars + 1).astype(int)
            cols = np.maximum.reduceat(self._peaks, np.minimum(idx[:-1], len(self._peaks) - 1))
            max_amp = h / 2.0 - 5.0
            amps = np.maximum(cols * max_amp, 1.0)

            path = QPainterPath()
            for i, a in enumerate(amps):
                x = i * step
                path.addRoundedRect(QRectF(x, mid - a, max(1.0, step - 0.6), a * 2.0), 0.7, 0.7)

            base = QColor(self._color)
            px = self._progress * w

            # Played region (vibrant vertical gradient)
            played_grad = QLinearGradient(0, 0, 0, h)
            top_c = QColor(base).lighter(130)
            mid_c = QColor(base).lighter(110)
            if self._dimmed:
                top_c.setAlpha(65)
                mid_c.setAlpha(55)
            else:
                top_c.setAlpha(235)
                mid_c.setAlpha(255)
            played_grad.setColorAt(0.0, top_c)
            played_grad.setColorAt(0.5, mid_c)
            played_grad.setColorAt(1.0, top_c)

            p.save()
            p.setClipRect(QRectF(0, 0, px, h), Qt.ClipOperation.IntersectClip)
            p.fillPath(path, played_grad)
            p.restore()

            # Unplayed region (subtle tinted silhouette)
            unplayed = QColor(base)
            unplayed.setAlpha(38 if self._dimmed else 105)
            p.save()
            p.setClipRect(QRectF(px, 0, w - px, h), Qt.ClipOperation.IntersectClip)
            p.fillPath(path, unplayed)
            p.restore()

            # Hover scrub guide
            if self._hover_x is not None:
                p.setPen(QPen(QColor(255, 255, 255, 65), 1.0))
                p.drawLine(QPointF(self._hover_x, 0), QPointF(self._hover_x, h))

            # Crisp playhead line + top indicator cap
            p.setPen(QPen(QColor(255, 255, 255, 235), 1.6))
            p.drawLine(QPointF(px, 0), QPointF(px, h))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 240))
            p.drawRoundedRect(QRectF(px - 2.5, 0, 5.0, 4.0), 1.5, 1.5)

        # Subtle inner border
        p.setPen(QPen(QColor(255, 255, 255, 14), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 8, 8)
        p.end()

    # ----- seeking & hover --------------------------------------------
    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            self._emit_seek(e.position().x())

    def mouseMoveEvent(self, e) -> None:
        self._hover_x = e.position().x()
        self.update()
        if e.buttons() & Qt.MouseButton.LeftButton:
            self._emit_seek(e.position().x())

    def leaveEvent(self, _e) -> None:
        self._hover_x = None
        self.update()

    def _emit_seek(self, x: float) -> None:
        if self.width() > 0:
            self.seekRequested.emit(min(max(x / self.width(), 0.0), 1.0))
