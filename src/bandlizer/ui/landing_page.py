"""Bandlizer landing / home page with drag-and-drop card and cached library."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from bandlizer import __version__
from bandlizer.cache import CacheEntry
from bandlizer.ui.icon import paint_logo_bars
from bandlizer.ui.track_strip import color_for


def _fmt_duration(seconds: float) -> str:
    seconds = max(0.0, seconds)
    m, s = divmod(int(seconds), 60)
    return f"{m}:{s:02d}"


class LogoMark(QWidget):
    """Crisp 4-bar stem equalizer mark used on the landing hero and header."""

    def __init__(self, size: int = 28, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(size, size)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_logo_bars(p, QRectF(0, 0, self.width(), self.height()))
        p.end()


class _StemDots(QWidget):
    """Row of tiny colored circles representing a track's separated stems."""

    def __init__(self, stems: list[str], parent: QWidget | None = None):
        super().__init__(parent)
        self._colors = [color_for(name, i) for i, name in enumerate(stems)]
        n = max(1, len(self._colors))
        self.setFixedSize(n * 11, 12)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        for i, c in enumerate(self._colors):
            p.setBrush(c)
            p.drawEllipse(QRectF(i * 11, 2, 7, 7))
        p.end()


class _DropIcon(QWidget):
    """Minimal vector audio-drop emblem."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(52, 52)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(QPen(QColor("#2c3450"), 1.5))
        p.setBrush(QColor("#1a1f33"))
        p.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), 14, 14)

        # Stylized waveform bars inside the badge
        bars = [0.28, 0.55, 0.85, 0.62, 0.36]
        bar_w = 3.5
        gap = 4.0
        total = len(bars) * bar_w + (len(bars) - 1) * gap
        x0 = (w - total) / 2.0
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#818cf8"))
        for i, frac in enumerate(bars):
            bh = 24.0 * frac
            p.drawRoundedRect(QRectF(x0 + i * (bar_w + gap), (h - bh) / 2.0, bar_w, bh), 1.75, 1.75)
        p.end()


class RecentTrackCard(QFrame):
    clicked = Signal(object)  # CacheEntry

    def __init__(self, entry: CacheEntry, parent: QWidget | None = None):
        super().__init__(parent)
        self.entry = entry
        self.setObjectName("RecentCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        name = QLabel(entry.source_name)
        name.setStyleSheet("font-weight: 600; font-size: 13px; color: #f1f5f9;")
        name.setWordWrap(False)

        meta = QLabel(f"{entry.model}  ·  {len(entry.stems)} stems  ·  {_fmt_duration(entry.duration)}")
        meta.setStyleSheet("color: #7d859a; font-size: 11px;")

        info = QVBoxLayout()
        info.setSpacing(3)
        info.addWidget(name)
        info.addWidget(meta)

        right = QVBoxLayout()
        right.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        right.setSpacing(4)
        right.addWidget(_StemDots(entry.stems), 0, Qt.AlignmentFlag.AlignRight)
        open_hint = QLabel("Open →")
        open_hint.setStyleSheet("color: #818cf8; font-size: 11px; font-weight: 600;")
        right.addWidget(open_hint, 0, Qt.AlignmentFlag.AlignRight)

        row = QHBoxLayout(self)
        row.setContentsMargins(14, 12, 14, 12)
        row.setSpacing(12)
        row.addLayout(info, 1)
        row.addLayout(right)

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.entry)
        super().mousePressEvent(e)


class LandingPage(QWidget):
    """Home screen: hero, drop card, Spotify loader, Bandle game launcher, and cached library."""

    openFileRequested = Signal()
    spotifyUrlSubmitted = Signal(str)
    playlistUrlSubmitted = Signal(str)
    resumeSessionRequested = Signal()
    cachedTrackSelected = Signal(object)  # CacheEntry

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        outer.addWidget(scroll)

        page = QWidget()
        page_lay = QHBoxLayout(page)
        page_lay.setContentsMargins(28, 24, 28, 28)

        # Centered column with comfortable max width
        col_wrap = QWidget()
        col_wrap.setMaximumWidth(860)
        col_wrap.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        col = QVBoxLayout(col_wrap)
        col.setSpacing(20)
        col.setContentsMargins(0, 0, 0, 0)

        # --- Resume banner (only visible when a track is loaded) ---
        self.resume_banner = QFrame()
        self.resume_banner.setObjectName("ResumeBanner")
        rb = QHBoxLayout(self.resume_banner)
        rb.setContentsMargins(16, 11, 14, 11)
        self.resume_label = QLabel("")
        self.resume_label.setStyleSheet("font-size: 13px; color: #e8ecf4;")
        self.resume_btn = QPushButton("Return to Mixer →")
        self.resume_btn.setObjectName("PrimaryButton")
        self.resume_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.resume_btn.clicked.connect(self.resumeSessionRequested)
        rb.addWidget(self.resume_label, 1)
        rb.addWidget(self.resume_btn)
        self.resume_banner.hide()
        col.addWidget(self.resume_banner)

        # --- Hero ---
        hero_row = QHBoxLayout()
        hero_row.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hero_row.setSpacing(12)
        hero_row.addWidget(LogoMark(34))
        hero_title = QLabel("Bandlizer")
        hero_title.setStyleSheet("font-size: 28px; font-weight: 800; color: #ffffff; letter-spacing: 0.3px;")
        hero_row.addWidget(hero_title)

        hero_ver = QLabel(f"v{__version__}")
        hero_ver.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hero_ver.setStyleSheet(
            'font-family: "Cascadia Mono", "Consolas", monospace; '
            "font-size: 11px; color: #646d82; margin-top: -2px;"
        )

        hero_sub = QLabel("Split any song into studio stems locally — mix drums, bass, vocals & more in sample-locked sync.")
        hero_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hero_sub.setWordWrap(True)
        hero_sub.setStyleSheet("font-size: 13px; color: #8b93a7;")

        hero_box = QVBoxLayout()
        hero_box.setSpacing(4)
        hero_box.addLayout(hero_row)
        hero_box.addWidget(hero_ver)
        hero_box.addSpacing(2)
        hero_box.addWidget(hero_sub)
        col.addLayout(hero_box)

        # --- Interactive Drop Card ---
        self.drop_card = QFrame()
        self.drop_card.setObjectName("DropCard")
        self.drop_card.setProperty("dragActive", False)
        dc = QVBoxLayout(self.drop_card)
        dc.setContentsMargins(28, 30, 28, 30)
        dc.setSpacing(10)
        dc.setAlignment(Qt.AlignmentFlag.AlignCenter)

        dc.addWidget(_DropIcon(), 0, Qt.AlignmentFlag.AlignCenter)

        drop_title = QLabel("Drop an audio file here")
        drop_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        drop_title.setStyleSheet("font-size: 17px; font-weight: 700; color: #ffffff; margin-top: 4px;")
        dc.addWidget(drop_title)

        drop_sub = QLabel("MP3, WAV, FLAC, OGG, or AIFF  ·  Runs 100% offline on your machine")
        drop_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        drop_sub.setStyleSheet("font-size: 12px; color: #7d859a;")
        dc.addWidget(drop_sub)

        open_btn = QPushButton("Choose Audio File...")
        open_btn.setObjectName("PrimaryButton")
        open_btn.setMinimumWidth(190)
        open_btn.setFixedHeight(38)
        open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        open_btn.clicked.connect(self.openFileRequested)
        dc.addSpacing(6)
        dc.addWidget(open_btn, 0, Qt.AlignmentFlag.AlignCenter)

        # Inline Spotify link bar inside the drop card
        div_row = QHBoxLayout()
        div_row.setContentsMargins(20, 12, 20, 2)
        div_row.setSpacing(10)
        line_l = QFrame()
        line_l.setFixedHeight(1)
        line_l.setStyleSheet("background: #232838;")
        line_r = QFrame()
        line_r.setFixedHeight(1)
        line_r.setStyleSheet("background: #232838;")
        or_lbl = QLabel("or paste a Spotify track link")
        or_lbl.setStyleSheet("font-size: 11px; color: #6d758a;")
        div_row.addWidget(line_l, 1)
        div_row.addWidget(or_lbl)
        div_row.addWidget(line_r, 1)
        dc.addLayout(div_row)

        sp_row = QHBoxLayout()
        sp_row.setContentsMargins(20, 2, 20, 0)
        sp_row.setSpacing(8)
        self.spotify_input = QLineEdit()
        self.spotify_input.setPlaceholderText("https://open.spotify.com/track/...")
        self.spotify_input.setFixedHeight(36)
        self.spotify_input.returnPressed.connect(self._submit_spotify)

        self.spotify_btn = QPushButton("Load Track")
        self.spotify_btn.setObjectName("SpotifyButton")
        self.spotify_btn.setFixedHeight(36)
        self.spotify_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.spotify_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.spotify_btn.clicked.connect(self._submit_spotify)

        sp_row.addWidget(self.spotify_input, 1)
        sp_row.addWidget(self.spotify_btn)
        dc.addLayout(sp_row)

        col.addWidget(self.drop_card)

        # --- Bandle Game Launcher Card ---
        bandle_card = QFrame()
        bandle_card.setObjectName("BandleLauncherCard")
        bc = QVBoxLayout(bandle_card)
        bc.setContentsMargins(22, 18, 22, 18)
        bc.setSpacing(10)

        b_hdr = QHBoxLayout()
        b_title = QLabel("Bandle Game Mode")
        b_title.setStyleSheet("font-size: 15px; font-weight: 800; color: #ffffff;")
        b_pill = QLabel("One Instrument at a Time")
        b_pill.setStyleSheet(
            "background: #2b2136; border: 1px solid #4a355e; border-radius: 9px; "
            "color: #fbbf24; font-size: 11px; font-weight: 600; padding: 2px 10px;"
        )
        b_hdr.addWidget(b_title)
        b_hdr.addSpacing(8)
        b_hdr.addWidget(b_pill)
        b_hdr.addStretch(1)
        bc.addLayout(b_hdr)

        b_sub = QLabel(
            "Paste a Spotify, Deezer, Apple Music, or YouTube playlist link. "
            "Bandlizer picks a mystery track, separates its instruments locally, and unlocks them one by one."
        )
        b_sub.setWordWrap(True)
        b_sub.setStyleSheet("font-size: 12px; color: #9ba3b8;")
        bc.addWidget(b_sub)

        b_row = QHBoxLayout()
        b_row.setSpacing(8)
        self.playlist_input = QLineEdit()
        self.playlist_input.setPlaceholderText("https://open.spotify.com/playlist/...")
        self.playlist_input.setFixedHeight(36)
        self.playlist_input.returnPressed.connect(self._submit_playlist)

        self.bandle_btn = QPushButton("Play Bandle")
        self.bandle_btn.setObjectName("BandleButton")
        self.bandle_btn.setFixedHeight(36)
        self.bandle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.bandle_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.bandle_btn.clicked.connect(self._submit_playlist)

        b_row.addWidget(self.playlist_input, 1)
        b_row.addWidget(self.bandle_btn)
        bc.addLayout(b_row)

        self.recent_pl_row_widget = QWidget()
        self.recent_pl_row = QHBoxLayout(self.recent_pl_row_widget)
        self.recent_pl_row.setContentsMargins(0, 2, 0, 0)
        self.recent_pl_row.setSpacing(6)
        self.recent_pl_row_widget.hide()
        bc.addWidget(self.recent_pl_row_widget)

        col.addWidget(bandle_card)

        # --- Recent / Cached Library ---
        self.recent_section = QWidget()
        rs_lay = QVBoxLayout(self.recent_section)
        rs_lay.setContentsMargins(0, 4, 0, 0)
        rs_lay.setSpacing(10)

        sec_hdr = QHBoxLayout()
        sec_title = QLabel("RECENT SEPARATIONS")
        sec_title.setObjectName("SectionTitle")
        self.recent_count = QLabel("")
        self.recent_count.setStyleSheet("font-size: 11px; color: #646c80;")
        sec_hdr.addWidget(sec_title)
        sec_hdr.addStretch(1)
        sec_hdr.addWidget(self.recent_count)
        rs_lay.addLayout(sec_hdr)

        self.recent_grid_widget = QWidget()
        self.recent_grid = QGridLayout(self.recent_grid_widget)
        self.recent_grid.setContentsMargins(0, 0, 0, 0)
        self.recent_grid.setSpacing(10)
        rs_lay.addWidget(self.recent_grid_widget)
        col.addWidget(self.recent_section)

        # --- Feature highlights ---
        feat_row = QHBoxLayout()
        feat_row.setSpacing(12)
        features = [
            ("Offline HTDemucs AI", "Automatic GPU acceleration with CPU fallback. No cloud, no limits."),
            ("Sample-Locked Sync", "Single-playhead mixing with mute, solo, volume & interactive waveforms."),
            ("Instant Cache & Export", "Reopen past songs in under a second and export stems as WAV, FLAC, or MP3."),
        ]
        for heading, desc in features:
            card = QFrame()
            card.setObjectName("FeatureCard")
            fl = QVBoxLayout(card)
            fl.setContentsMargins(14, 12, 14, 12)
            fl.setSpacing(4)
            h_lbl = QLabel(heading)
            h_lbl.setStyleSheet("font-size: 12px; font-weight: 700; color: #e2e8f0;")
            d_lbl = QLabel(desc)
            d_lbl.setWordWrap(True)
            d_lbl.setStyleSheet("font-size: 11px; color: #7d859a;")
            fl.addWidget(h_lbl)
            fl.addWidget(d_lbl)
            feat_row.addWidget(card, 1)
        col.addLayout(feat_row)
        col.addStretch(1)

        page_lay.addStretch(1)
        page_lay.addWidget(col_wrap, 10)
        page_lay.addStretch(1)
        scroll.setWidget(page)

    # ------------------------------------------------------------------
    def _submit_spotify(self) -> None:
        url = self.spotify_input.text().strip()
        if url:
            self.spotifyUrlSubmitted.emit(url)

    def clear_spotify_input(self) -> None:
        self.spotify_input.clear()

    def _submit_playlist(self) -> None:
        url = self.playlist_input.text().strip()
        if url:
            self.playlistUrlSubmitted.emit(url)

    def clear_playlist_input(self) -> None:
        self.playlist_input.clear()

    def set_recent_playlists(self, items: list[tuple[str, str]]) -> None:
        """Show recent ``(name, url)`` playlist chips."""
        while self.recent_pl_row.count():
            it = self.recent_pl_row.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        if not items:
            self.recent_pl_row_widget.hide()
            return
        lbl = QLabel("Recent:")
        lbl.setStyleSheet("font-size: 11px; color: #7d859a;")
        self.recent_pl_row.addWidget(lbl)
        for name, url in items[:4]:
            chip = QPushButton(name[:26] + ("…" if len(name) > 26 else ""))
            chip.setObjectName("PlaylistChip")
            chip.setToolTip(url)
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            chip.clicked.connect(lambda _=False, u=url: self.playlistUrlSubmitted.emit(u))
            self.recent_pl_row.addWidget(chip)
        self.recent_pl_row.addStretch(1)
        self.recent_pl_row_widget.show()

    def set_drag_active(self, active: bool) -> None:
        if self.drop_card.property("dragActive") != active:
            self.drop_card.setProperty("dragActive", active)
            self.drop_card.style().unpolish(self.drop_card)
            self.drop_card.style().polish(self.drop_card)

    def set_active_session(
        self,
        label: str | None,
        playing: bool = False,
        mode: str = "mixer",
    ) -> None:
        if label:
            if mode == "bandle":
                self.resume_label.setText(f"<b style='color:#fbbf24'>Bandle Active:</b> &nbsp;{label}")
                self.resume_btn.setText("Return to Bandle →")
            else:
                state = "Playing" if playing else "Loaded"
                self.resume_label.setText(f"<b style='color:#818cf8'>{state}:</b> &nbsp;{label}")
                self.resume_btn.setText("Return to Mixer →")
            self.resume_banner.show()
        else:
            self.resume_banner.hide()

    def set_recent_entries(self, entries: list[CacheEntry]) -> None:
        while self.recent_grid.count():
            item = self.recent_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        shown = entries[:8]
        if not shown:
            self.recent_section.hide()
            return

        self.recent_section.show()
        self.recent_count.setText(f"{len(entries)} cached {'track' if len(entries) == 1 else 'tracks'}")
        for idx, entry in enumerate(shown):
            card = RecentTrackCard(entry)
            card.clicked.connect(self.cachedTrackSelected)
            self.recent_grid.addWidget(card, idx // 2, idx % 2)
