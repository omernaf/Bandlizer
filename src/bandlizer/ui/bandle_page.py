"""Bandle game page: progressive per-instrument reveal & playlist guessing."""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from bandlizer.audio_io import compute_peaks
from bandlizer.bandle import BandleRound, BandleSession
from bandlizer.ui.guess_input import GuessInput
from bandlizer.ui.track_strip import color_for
from bandlizer.ui.waveform import WaveformView


class _StageChip(QPushButton):
    """Interactive chip for one Bandle stem stage (locked vs unlocked/toggleable)."""

    def __init__(self, stage_num: int, stem_index: int, stem_name: str, hint: str = "", parent=None):
        super().__init__(parent)
        self.stage_num = stage_num
        self.stem_index = stem_index
        self.stem_name = stem_name
        self.hint = hint
        self._color = color_for(stem_name, stem_index)
        self._unlocked = False
        self._active = False
        self.setCheckable(True)
        self.setChecked(False)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMinimumHeight(44)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._refresh_visual()

    def set_stage_state(self, unlocked: bool, current: bool, audible: bool = True) -> None:
        self._unlocked = unlocked
        self._active = current
        self.setEnabled(unlocked)
        self.setCursor(Qt.CursorShape.PointingHandCursor if unlocked else Qt.CursorShape.ArrowCursor)
        self.blockSignals(True)
        self.setChecked(unlocked and audible)
        self.blockSignals(False)
        self._refresh_visual()

    def _refresh_visual(self) -> None:
        title = self.stem_name.title()
        sub = f" ({self.hint})" if self.hint else ""
        if self._unlocked:
            label = f"{self.stage_num}. {title}{sub}"
            if self.isChecked():
                border = self._color.name()
                bg = "#1d2233" if self._active else "#181c28"
                fg = "#ffffff"
            else:
                border = "#282e3f"
                bg = "#12151d"
                fg = "#677085"
            self.setToolTip(f"Click to mute/unmute {title}")
        else:
            label = f"{self.stage_num}. 🔒 {title}{sub}"
            border = "#1e2330"
            bg = "#10131a"
            fg = "#4f5669"
            self.setToolTip("Locked — guess or skip to unlock")

        self.setText(label)
        self.setStyleSheet(
            f"QPushButton {{ background: {bg}; color: {fg}; border: 1.5px solid {border}; "
            f"border-radius: 9px; padding: 6px 10px; font-size: 12px; font-weight: 600; }}"
            f"QPushButton:hover:enabled {{ background: #23293d; }}"
        )


class BandlePage(QWidget):
    """Interactive Bandle guessing game screen."""

    guessSubmitted = Signal(str)
    skipRequested = Signal()
    giveUpRequested = Signal()
    nextRoundRequested = Signal()
    openInMixerRequested = Signal()
    stemToggled = Signal(int, bool)  # stem_index, audible
    playToggled = Signal()
    restartRequested = Signal()
    seekRequested = Signal(float)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._chips: list[_StageChip] = []
        self._stems: np.ndarray | None = None
        self._round: BandleRound | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        outer.addWidget(scroll)

        page = QWidget()
        page_lay = QHBoxLayout(page)
        page_lay.setContentsMargins(24, 18, 24, 24)

        col_wrap = QWidget()
        col_wrap.setMaximumWidth(820)
        col_wrap.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        col = QVBoxLayout(col_wrap)
        col.setSpacing(14)
        col.setContentsMargins(0, 0, 0, 0)

        # --- Playlist & Stats Header Card ---
        hdr_card = QFrame()
        hdr_card.setObjectName("BandleCard")
        hl = QHBoxLayout(hdr_card)
        hl.setContentsMargins(16, 12, 16, 12)
        hl.setSpacing(14)

        self.pl_thumb = QLabel()
        self.pl_thumb.setFixedSize(46, 46)
        self.pl_thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pl_thumb.setStyleSheet(
            "background: #1d2233; border: 1px solid #2d354d; border-radius: 8px; font-size: 20px;"
        )
        self.pl_thumb.setText("🎵")

        pl_info = QVBoxLayout()
        pl_info.setSpacing(2)
        self.pl_name = QLabel("Bandle Mode")
        self.pl_name.setStyleSheet("font-size: 15px; font-weight: 700; color: #ffffff;")
        self.pl_meta = QLabel("")
        self.pl_meta.setStyleSheet("font-size: 12px; color: #8b93a7;")
        pl_info.addWidget(self.pl_name)
        pl_info.addWidget(self.pl_meta)

        self.streak_badge = QLabel("Streak: 0")
        self.streak_badge.setObjectName("MetaBadge")
        self.score_badge = QLabel("Wins: 0/0")
        self.score_badge.setObjectName("MetaBadge")

        hl.addWidget(self.pl_thumb)
        hl.addLayout(pl_info, 1)
        hl.addWidget(self.streak_badge)
        hl.addWidget(self.score_badge)
        col.addWidget(hdr_card)

        # --- Instruments & Composite Waveform Card ---
        player_card = QFrame()
        player_card.setObjectName("BandleCard")
        pl_lay = QVBoxLayout(player_card)
        pl_lay.setContentsMargins(18, 16, 18, 16)
        pl_lay.setSpacing(12)

        stage_hdr = QHBoxLayout()
        self.stage_label = QLabel("Stage 1 of 4")
        self.stage_label.setStyleSheet("font-size: 13px; font-weight: 700; color: #ffffff;")
        self.stage_hint = QLabel("Listen to the unlocked instruments and guess the song")
        self.stage_hint.setStyleSheet("font-size: 12px; color: #8b93a7;")
        stage_hdr.addWidget(self.stage_label)
        stage_hdr.addStretch(1)
        stage_hdr.addWidget(self.stage_hint)
        pl_lay.addLayout(stage_hdr)

        self.chips_row = QHBoxLayout()
        self.chips_row.setSpacing(8)
        pl_lay.addLayout(self.chips_row)

        # Composite waveform of currently active unlocked stems
        wave_row = QHBoxLayout()
        wave_row.setSpacing(10)

        self.play_btn = QPushButton("▶  Play")
        self.play_btn.setObjectName("PlayButton")
        self.play_btn.setFixedSize(112, 38)
        self.play_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.play_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.play_btn.clicked.connect(self.playToggled)

        self.replay_btn = QPushButton("↺")
        self.replay_btn.setObjectName("TransportIcon")
        self.replay_btn.setFixedSize(36, 36)
        self.replay_btn.setToolTip("Restart 30s preview from 0:00")
        self.replay_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.replay_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.replay_btn.clicked.connect(self.restartRequested)

        self.wave = WaveformView(QColor("#818cf8"))
        self.wave.setMinimumHeight(66)
        self.wave.seekRequested.connect(self.seekRequested)

        wave_row.addWidget(self.play_btn)
        wave_row.addWidget(self.replay_btn)
        wave_row.addWidget(self.wave, 1)
        pl_lay.addLayout(wave_row)
        col.addWidget(player_card)

        # --- Guessing Panel (hidden when round finishes) ---
        self.guess_card = QFrame()
        self.guess_card.setObjectName("BandleCard")
        gc = QVBoxLayout(self.guess_card)
        gc.setContentsMargins(18, 16, 18, 16)
        gc.setSpacing(10)

        self.guess_input = GuessInput()
        self.guess_input.guessSubmitted.connect(self.guessSubmitted)
        self.guess_input.skipRequested.connect(self.skipRequested)
        gc.addWidget(self.guess_input)

        act_row = QHBoxLayout()
        act_row.setSpacing(10)
        act_row.addStretch(1)

        self.give_up_btn = QPushButton("Give Up && Reveal")
        self.give_up_btn.setObjectName("DangerGhostButton")
        self.give_up_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.give_up_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.give_up_btn.clicked.connect(self.giveUpRequested)

        act_row.addWidget(self.give_up_btn)
        gc.addLayout(act_row)
        col.addWidget(self.guess_card)

        # --- Reveal Card (shown once round finishes) ---
        self.reveal_card = QFrame()
        self.reveal_card.setObjectName("RevealCard")
        rc = QHBoxLayout(self.reveal_card)
        rc.setContentsMargins(20, 18, 20, 18)
        rc.setSpacing(18)

        self.cover_label = QLabel()
        self.cover_label.setFixedSize(112, 112)
        self.cover_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cover_label.setStyleSheet(
            "background: #10131a; border: 1px solid #2b3248; border-radius: 12px; font-size: 32px;"
        )
        self.cover_label.setText("🎶")

        rev_info = QVBoxLayout()
        rev_info.setSpacing(5)
        self.reveal_status = QLabel("")
        self.reveal_status.setStyleSheet("font-size: 13px; font-weight: 700;")
        self.reveal_title = QLabel("")
        self.reveal_title.setStyleSheet("font-size: 20px; font-weight: 800; color: #ffffff;")
        self.reveal_title.setWordWrap(True)
        self.reveal_artist = QLabel("")
        self.reveal_artist.setStyleSheet("font-size: 14px; color: #9ba3b8;")

        rev_btns = QHBoxLayout()
        rev_btns.setSpacing(10)
        self.next_btn = QPushButton("Play Next →")
        self.next_btn.setObjectName("PrimaryButton")
        self.next_btn.setFixedHeight(38)
        self.next_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.next_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.next_btn.clicked.connect(self.nextRoundRequested)

        self.open_mixer_btn = QPushButton("Open in Studio Mixer")
        self.open_mixer_btn.setFixedHeight(38)
        self.open_mixer_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_mixer_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.open_mixer_btn.clicked.connect(self.openInMixerRequested)

        rev_btns.addWidget(self.next_btn)
        rev_btns.addWidget(self.open_mixer_btn)
        rev_btns.addStretch(1)

        rev_info.addWidget(self.reveal_status)
        rev_info.addWidget(self.reveal_title)
        rev_info.addWidget(self.reveal_artist)
        rev_info.addSpacing(8)
        rev_info.addLayout(rev_btns)

        rc.addWidget(self.cover_label)
        rc.addLayout(rev_info, 1)
        self.reveal_card.hide()
        col.addWidget(self.reveal_card)

        # --- Attempt History ---
        self.attempts_card = QFrame()
        self.attempts_card.setObjectName("BandleCard")
        ac = QVBoxLayout(self.attempts_card)
        ac.setContentsMargins(16, 12, 16, 12)
        ac.setSpacing(6)
        att_hdr = QLabel("ATTEMPTS")
        att_hdr.setObjectName("SectionTitle")
        ac.addWidget(att_hdr)
        self.attempts_layout = QVBoxLayout()
        self.attempts_layout.setSpacing(5)
        ac.addLayout(self.attempts_layout)
        self.attempts_card.hide()
        col.addWidget(self.attempts_card)

        col.addStretch(1)
        page_lay.addStretch(1)
        page_lay.addWidget(col_wrap, 10)
        page_lay.addStretch(1)
        scroll.setWidget(page)

    # ============================================================== public API
    def set_playlist_header(self, session: BandleSession, thumb_bytes: bytes | None = None) -> None:
        pl = session.playlist
        self.pl_name.setText(pl.name)
        owner = f"by {pl.owner}  ·  " if pl.owner else ""
        self.pl_meta.setText(f"{owner}{len(pl.tracks)} songs")
        self.guess_input.set_tracks(pl.tracks)
        if thumb_bytes:
            pm = QPixmap()
            if pm.loadFromData(thumb_bytes):
                scaled = pm.scaled(46, 46, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                   Qt.TransformationMode.SmoothTransformation)
                self.pl_thumb.setPixmap(scaled)
        else:
            self.pl_thumb.setPixmap(QPixmap())
            self.pl_thumb.setText("🎵")
        self.update_stats(session)

    def update_stats(self, session: BandleSession) -> None:
        self.streak_badge.setText(f"Streak: {session.streak}")
        self.score_badge.setText(f"Wins: {session.rounds_won}/{session.rounds_played}")

    def start_round(
        self,
        rnd: BandleRound,
        stems: np.ndarray,
        stem_tags: dict[str, list[str]],
        cover_bytes: bytes | None = None,
    ) -> None:
        self._round = rnd
        self._stems = stems

        # Rebuild stage chips
        self._chips.clear()
        while self.chips_row.count():
            item = self.chips_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        for stage_i, stem_idx in enumerate(rnd.stage_indices):
            name = rnd.stem_names[stem_idx]
            hint = ", ".join(stem_tags.get(name, [])[:2])
            chip = _StageChip(stage_i + 1, stem_idx, name, hint=hint)
            chip.clicked.connect(lambda checked, idx=stem_idx: self._on_chip_clicked(idx, checked))
            self.chips_row.addWidget(chip)
            self._chips.append(chip)

        # Prepare reveal cover art (stays hidden until round ends)
        if cover_bytes:
            pm = QPixmap()
            if pm.loadFromData(cover_bytes):
                self.cover_label.setPixmap(
                    pm.scaled(112, 112, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                              Qt.TransformationMode.SmoothTransformation)
                )
        else:
            self.cover_label.setPixmap(QPixmap())
            self.cover_label.setText("🎶")

        self.guess_input.clear()
        self.reveal_card.hide()
        self.guess_card.show()
        self.refresh_round_state(audible_indices=set(rnd.unlocked_stem_indices))

    def refresh_round_state(self, audible_indices: set[int]) -> None:
        rnd = self._round
        if rnd is None:
            return

        unlocked_set = rnd.revealed_stage_indices
        for stage_i, chip in enumerate(self._chips):
            is_unlocked = chip.stem_index in unlocked_set
            is_current = (not rnd.finished) and (stage_i == rnd.unlocked_count - 1)
            chip.set_stage_state(is_unlocked, is_current, audible=(chip.stem_index in audible_indices))

        if rnd.finished:
            self.stage_label.setText("All instruments unlocked!")
            self.stage_hint.setText("Click any instrument chip to solo or mute it")
            self.guess_card.hide()
            self.reveal_card.show()
            if rnd.won:
                self.reveal_status.setText(f"✓  Solved in {len(rnd.attempts)} / {rnd.total_stages}!")
                self.reveal_status.setStyleSheet("font-size: 13px; font-weight: 700; color: #34d399;")
            else:
                self.reveal_status.setText("Answer Revealed")
                self.reveal_status.setStyleSheet("font-size: 13px; font-weight: 700; color: #fbbf24;")
            self.reveal_title.setText(rnd.answer.title)
            self.reveal_artist.setText(rnd.answer.artist)
        else:
            cur_name = rnd.current_stage_stem.title()
            self.stage_label.setText(f"Stage {rnd.unlocked_count} of {rnd.total_stages}  ·  + {cur_name}")
            self.stage_hint.setText("Click unlocked chips to toggle individual instruments")
            if rnd.unlocked_count < rnd.total_stages:
                nxt_name = rnd.stem_names[rnd.stage_indices[rnd.unlocked_count]].title()
                self.guess_input.set_skip_label("Skip →", f"Skip and unlock {nxt_name}")
            else:
                self.guess_input.set_skip_label("Skip", "Skip final stage and reveal song")

        self._rebuild_attempts()
        self._update_composite_waveform(audible_indices)

    def _on_chip_clicked(self, stem_index: int, checked: bool) -> None:
        self.stemToggled.emit(stem_index, checked)

    def _rebuild_attempts(self) -> None:
        while self.attempts_layout.count():
            item = self.attempts_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        rnd = self._round
        if not rnd or not rnd.attempts:
            self.attempts_card.hide()
            return
        self.attempts_card.show()
        for i, att in enumerate(rnd.attempts, 1):
            row = QFrame()
            if att.correct:
                bg, border, fg = "#132920", "#10b981", "#6ee7b7"
                body = f"✓  {att.text}"
            elif att.same_artist:
                bg, border, fg = "#2b2012", "#f59e0b", "#fcd34d"
                body = f"Same artist!  ·  {att.text}"
            elif att.kind == "guess":
                bg, border, fg = "#2a161b", "#ef4444", "#fca5a5"
                body = f"✕  {att.text}"
            else:
                bg, border, fg = "#1a1e2a", "#2c3347", "#9ba3b8"
                body = f"→  {att.text}"
            row.setStyleSheet(
                f"background: {bg}; border: 1px solid {border}; border-radius: 7px;"
            )
            rl = QHBoxLayout(row)
            rl.setContentsMargins(12, 6, 12, 6)
            lbl = QLabel(f"<b>#{i} {att.stage_stem.title()}</b>  ·  {body}")
            lbl.setStyleSheet(f"color: {fg}; font-size: 12px; border: none; background: transparent;")
            rl.addWidget(lbl)
            self.attempts_layout.addWidget(row)

    def _update_composite_waveform(self, audible_indices: set[int]) -> None:
        if self._stems is None:
            return
        full_mix = self._stems.sum(axis=0)
        ref = float(np.abs(full_mix).max())
        if audible_indices:
            idx_list = sorted(i for i in audible_indices if 0 <= i < self._stems.shape[0])
            active = self._stems[idx_list].sum(axis=0) if idx_list else np.zeros_like(full_mix)
        else:
            active = np.zeros_like(full_mix)
        self.wave.set_peaks(compute_peaks(active), reference=ref if ref > 0 else None)

    def set_playing(self, playing: bool) -> None:
        self.play_btn.setText("❚❚  Pause" if playing else "▶  Play")

    def set_progress(self, fraction: float) -> None:
        self.wave.set_progress(fraction)
