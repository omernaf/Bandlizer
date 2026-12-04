"""Searchable playlist autocomplete input for Bandle guesses."""

from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from bandlizer.bandle import rank_suggestions
from bandlizer.playlist import PlaylistTrack


class GuessInput(QWidget):
    """Search box with inline autocomplete dropdown, Guess, and Skip buttons on one row."""

    guessSubmitted = Signal(str)
    skipRequested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._tracks: list[PlaylistTrack] = []

        self.line = QLineEdit()
        self.line.setPlaceholderText("Search & guess a song from this playlist...")
        self.line.setFixedHeight(40)
        self.line.textChanged.connect(self._on_text_changed)
        self.line.returnPressed.connect(self._submit_current)
        self.line.installEventFilter(self)

        self.guess_btn = QPushButton("Guess")
        self.guess_btn.setObjectName("PrimaryButton")
        self.guess_btn.setFixedHeight(40)
        self.guess_btn.setMinimumWidth(92)
        self.guess_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.guess_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.guess_btn.clicked.connect(self._submit_current)

        self.skip_btn = QPushButton("Skip")
        self.skip_btn.setFixedHeight(40)
        self.skip_btn.setMinimumWidth(92)
        self.skip_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.skip_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.skip_btn.clicked.connect(self._on_skip_clicked)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addWidget(self.line, 1)
        row.addWidget(self.guess_btn)
        row.addWidget(self.skip_btn)

        self.popup = QListWidget()
        self.popup.setObjectName("GuessList")
        self.popup.setMaximumHeight(196)
        self.popup.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.popup.itemClicked.connect(self._on_item_clicked)
        self.popup.hide()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        lay.addLayout(row)
        lay.addWidget(self.popup)

    def set_tracks(self, tracks: list[PlaylistTrack]) -> None:
        self._tracks = list(tracks)
        self.clear()

    def clear(self) -> None:
        self.line.blockSignals(True)
        self.line.clear()
        self.line.blockSignals(False)
        self.popup.clear()
        self.popup.hide()

    def focus_input(self) -> None:
        self.line.setFocus()

    def set_skip_label(self, text: str, tooltip: str = "") -> None:
        self.skip_btn.setText(text)
        self.skip_btn.setToolTip(tooltip)

    def _on_skip_clicked(self) -> None:
        self.line.clearFocus()
        self.clear()
        self.skipRequested.emit()

    def _hide_if_unfocused(self) -> None:
        if not self.line.hasFocus():
            self.popup.hide()

    # ------------------------------------------------------------------
    def _refresh_list(self, text: str) -> None:
        matches = rank_suggestions(self._tracks, text, limit=40)
        self.popup.clear()
        for track in matches:
            item = QListWidgetItem(track.display)
            item.setData(Qt.ItemDataRole.UserRole, track.display)
            self.popup.addItem(item)
        if matches and self.line.hasFocus():
            self.popup.setFixedHeight(min(196, len(matches) * 34 + 12))
            self.popup.setCurrentRow(0)
            self.popup.show()
        else:
            self.popup.hide()

    def _on_text_changed(self, text: str) -> None:
        self._refresh_list(text)

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        val = item.data(Qt.ItemDataRole.UserRole) or item.text()
        self.clear()
        self.guessSubmitted.emit(str(val))

    def _submit_current(self) -> None:
        text = self.line.text().strip()
        if not text:
            return
        # If the user highlighted an autocomplete entry, use its canonical display name
        cur = self.popup.currentItem()
        if self.popup.isVisible() and cur is not None:
            text = str(cur.data(Qt.ItemDataRole.UserRole) or cur.text())
        self.clear()
        self.guessSubmitted.emit(text)

    def eventFilter(self, obj, event) -> bool:
        if obj is self.line:
            etype = event.type()
            if etype == QEvent.Type.FocusIn:
                self._refresh_list(self.line.text())
            elif etype == QEvent.Type.FocusOut:
                # Delay hiding slightly so clicks on buttons below the dropdown still register
                QTimer.singleShot(120, self._hide_if_unfocused)
            elif etype == QEvent.Type.KeyPress:
                key = event.key()
                if key == Qt.Key.Key_Down and self.popup.count() > 0:
                    if not self.popup.isVisible():
                        self.popup.show()
                    nxt = (self.popup.currentRow() + 1) % self.popup.count()
                    self.popup.setCurrentRow(nxt)
                    return True
                if key == Qt.Key.Key_Up and self.popup.count() > 0 and self.popup.isVisible():
                    prv = (self.popup.currentRow() - 1) % self.popup.count()
                    self.popup.setCurrentRow(prv)
                    return True
                if key == Qt.Key.Key_Escape and self.popup.isVisible():
                    self.popup.hide()
                    return True
        return super().eventFilter(obj, event)
