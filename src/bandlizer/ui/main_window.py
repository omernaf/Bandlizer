"""Bandlizer main window."""

from __future__ import annotations

import json
import os
from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from bandlizer import APP_NAME, __version__
from bandlizer.audio_io import READ_EXTENSIONS, compute_peaks
from bandlizer.bandle import BandleRound, BandleSession, prepare_bandle_stems
from bandlizer.cache import CacheEntry
from bandlizer.config import DEFAULT_MODEL, MODELS
from bandlizer.playback.mixer import Mixer
from bandlizer.playback.player import Player
from bandlizer.playlist import PlaylistData
from bandlizer.service import LoadedTrack, SeparationService
from bandlizer.ui.bandle_page import BandlePage
from bandlizer.ui.export_dialog import ExportDialog
from bandlizer.ui.icon import build_app_icon, set_windows_app_id
from bandlizer.ui.landing_page import LandingPage, LogoMark
from bandlizer.ui.track_strip import TrackStrip
from bandlizer.ui.workers import (
    BandlePreparedRound,
    BandleRoundWorker,
    CacheLoadWorker,
    ExportJob,
    ExportWorker,
    PlaylistLoadWorker,
    SeparationWorker,
    SpotifySeparationWorker,
)

PAGE_HOME = 0
PAGE_PROGRESS = 1
PAGE_MIXER = 2
PAGE_BANDLE = 3


def fmt_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    m, s = divmod(int(seconds), 60)
    return f"{m}:{s:02d}"


def available_devices() -> list[tuple[str, str]]:
    """(label, value) pairs. Avoids importing torch on the UI thread at startup cost only once."""
    devices = [("Auto", "auto"), ("CPU", "cpu")]
    try:
        import torch

        if torch.cuda.is_available():
            for i in range(torch.cuda.device_count()):
                devices.insert(1, (f"GPU: {torch.cuda.get_device_name(i)}", f"cuda:{i}"))
        if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
            devices.insert(1, ("Apple GPU (MPS)", "mps"))
    except Exception:  # noqa: BLE001
        pass
    return devices


class MainWindow(QMainWindow):
    _finishedFromAudio = Signal()

    def __init__(self, service: SeparationService | None = None):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(build_app_icon())
        self.resize(1140, 720)
        self.setMinimumSize(860, 560)
        self.setAcceptDrops(True)
        self.settings = QSettings(APP_NAME, APP_NAME)
        self.service = service or SeparationService()
        self.track: LoadedTrack | None = None
        self.mixer: Mixer | None = None
        self.strips: list[TrackStrip] = []
        self.worker: (
            SeparationWorker
            | CacheLoadWorker
            | SpotifySeparationWorker
            | PlaylistLoadWorker
            | BandleRoundWorker
            | None
        ) = None
        self.export_worker: ExportWorker | None = None
        self._scrubbing = False
        self._active_mode: str = "mixer"  # "mixer" | "bandle"
        self.bandle_session: BandleSession | None = None
        self.bandle_round: BandleRound | None = None
        self.bandle_prepared: BandlePreparedRound | None = None
        self._bandle_audible: set[int] = set()
        self._pending_bandle_start = False

        # audio-thread -> UI thread via queued signal
        self._finishedFromAudio.connect(self._on_playback_finished, Qt.ConnectionType.QueuedConnection)
        self.player = Player(on_finished=self._finishedFromAudio.emit)

        self._build_menu()
        self._build_ui()
        self._set_loaded(False)
        self.service.cache.prune()
        self._refresh_recent()
        self._refresh_recent_playlists()

        self.timer = QTimer(self)
        self.timer.setInterval(33)  # ~30 fps playhead updates
        self.timer.timeout.connect(self._tick)
        self.timer.start()

        ok, msg = Player.available()
        if not ok:
            self.statusBar().showMessage(msg)

    # ================================================================ UI
    def _build_menu(self) -> None:
        file_menu = self.menuBar().addMenu("&File")
        self.home_act = QAction("&Home", self, shortcut=QKeySequence("Ctrl+H"), triggered=self.show_home)
        self.open_act = QAction("&Open...", self, shortcut=QKeySequence.StandardKey.Open, triggered=self.open_dialog)
        self.spotify_act = QAction(
            "Open &Spotify Link...", self, shortcut=QKeySequence("Ctrl+L"), triggered=self.open_spotify_dialog
        )
        self.bandle_act = QAction(
            "Play &Bandle (Playlist)...", self, shortcut=QKeySequence("Ctrl+B"), triggered=self.open_bandle_dialog
        )
        self.export_act = QAction("&Export stems...", self, shortcut=QKeySequence("Ctrl+E"), triggered=self.export_stems)
        self.resplit_act = QAction("Re-run separation (ignore cache)", self, triggered=self._resplit)
        quit_act = QAction("&Quit", self, shortcut=QKeySequence.StandardKey.Quit, triggered=self.close)
        file_menu.addActions([
            self.home_act,
            self.open_act,
            self.spotify_act,
            self.bandle_act,
            self.export_act,
            self.resplit_act,
        ])
        file_menu.addSeparator()
        file_menu.addAction(quit_act)

        cache_menu = self.menuBar().addMenu("&Cache")
        cache_menu.addAction(QAction("Open cache folder", self, triggered=self._open_cache_folder))
        cache_menu.addAction(QAction("Clear cache...", self, triggered=self._clear_cache))

        help_menu = self.menuBar().addMenu("&Help")
        help_menu.addAction(QAction("About", self, triggered=self._about))

    def _build_ui(self) -> None:
        # --- Header bar ---
        header = QFrame()
        header.setObjectName("HeaderBar")
        header.setFixedHeight(54)

        brand_wrap = QPushButton()
        brand_wrap.setObjectName("BrandButton")
        brand_wrap.setCursor(Qt.CursorShape.PointingHandCursor)
        brand_wrap.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        brand_wrap.setToolTip("Return to Home (Ctrl+H)")
        brand_wrap.clicked.connect(self.show_home)
        bl = QVBoxLayout(brand_wrap)
        bl.setContentsMargins(8, 3, 10, 3)
        bl.setSpacing(0)
        brand_top = QHBoxLayout()
        brand_top.setContentsMargins(0, 0, 0, 0)
        brand_top.setSpacing(7)
        brand_top.addWidget(LogoMark(18))
        brand_text = QLabel("Bandlizer")
        brand_text.setStyleSheet("font-size: 14px; font-weight: 800; color: #ffffff;")
        brand_top.addWidget(brand_text)
        brand_ver = QLabel(f"v{__version__}")
        brand_ver.setAlignment(Qt.AlignmentFlag.AlignCenter)
        brand_ver.setStyleSheet(
            'font-family: "Cascadia Mono", "Consolas", monospace; '
            "font-size: 9px; color: #6e778c;"
        )
        bl.addLayout(brand_top)
        bl.addWidget(brand_ver)
        brand_wrap.setFixedSize(118, 42)

        # Segmented Home / Mixer navigation
        nav_group = QFrame()
        nav_group.setObjectName("NavGroup")
        ng_lay = QHBoxLayout(nav_group)
        ng_lay.setContentsMargins(3, 3, 3, 3)
        ng_lay.setSpacing(2)

        self.home_tab = QPushButton("Home")
        self.home_tab.setObjectName("NavTab")
        self.home_tab.setCheckable(True)
        self.home_tab.setChecked(True)
        self.home_tab.setCursor(Qt.CursorShape.PointingHandCursor)
        self.home_tab.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.home_tab.clicked.connect(self.show_home)

        self.mixer_tab = QPushButton("Mixer")
        self.mixer_tab.setObjectName("NavTab")
        self.mixer_tab.setCheckable(True)
        self.mixer_tab.setEnabled(False)
        self.mixer_tab.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mixer_tab.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.mixer_tab.clicked.connect(self.show_mixer)

        self.bandle_tab = QPushButton("Bandle")
        self.bandle_tab.setObjectName("NavTab")
        self.bandle_tab.setCheckable(True)
        self.bandle_tab.setEnabled(False)
        self.bandle_tab.setCursor(Qt.CursorShape.PointingHandCursor)
        self.bandle_tab.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.bandle_tab.clicked.connect(self.show_bandle)

        self._nav_btn_group = QButtonGroup(self)
        self._nav_btn_group.setExclusive(True)
        self._nav_btn_group.addButton(self.home_tab)
        self._nav_btn_group.addButton(self.mixer_tab)
        self._nav_btn_group.addButton(self.bandle_tab)
        ng_lay.addWidget(self.home_tab)
        ng_lay.addWidget(self.mixer_tab)
        ng_lay.addWidget(self.bandle_tab)

        # Model + Device selectors
        self.model_combo = QComboBox()
        for name, desc in MODELS.items():
            self.model_combo.addItem(desc, name)
        idx = self.model_combo.findData(self.settings.value("model", DEFAULT_MODEL))
        self.model_combo.setCurrentIndex(max(idx, 0))
        self.model_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.model_combo.setMaximumWidth(235)

        self.device_combo = QComboBox()
        for label, value in available_devices():
            self.device_combo.addItem(label, value)
        idx = self.device_combo.findData(self.settings.value("device", "auto"))
        self.device_combo.setCurrentIndex(max(idx, 0))
        self.device_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.device_combo.setMaximumWidth(240)

        self.open_btn = QPushButton("Open...")
        self.open_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_btn.clicked.connect(self.open_dialog)

        self.export_btn = QPushButton("Export")
        self.export_btn.setObjectName("PrimaryButton")
        self.export_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.export_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.export_btn.clicked.connect(self.export_stems)

        hdr = QHBoxLayout(header)
        hdr.setContentsMargins(14, 0, 16, 0)
        hdr.setSpacing(10)
        hdr.addWidget(brand_wrap)
        hdr.addWidget(nav_group)
        hdr.addStretch(1)
        model_lbl = QLabel("Model")
        model_lbl.setStyleSheet("color: #7d859a; font-size: 11px; font-weight: 600;")
        dev_lbl = QLabel("Device")
        dev_lbl.setStyleSheet("color: #7d859a; font-size: 11px; font-weight: 600;")
        hdr.addWidget(model_lbl)
        hdr.addWidget(self.model_combo)
        hdr.addSpacing(4)
        hdr.addWidget(dev_lbl)
        hdr.addWidget(self.device_combo)
        hdr.addSpacing(6)
        hdr.addWidget(self.open_btn)
        hdr.addWidget(self.export_btn)

        # --- Page 0: Landing page ---
        self.landing_page = LandingPage()
        self.landing_page.openFileRequested.connect(self.open_dialog)
        self.landing_page.spotifyUrlSubmitted.connect(self.open_spotify_url)
        self.landing_page.playlistUrlSubmitted.connect(self.start_bandle_playlist)
        self.landing_page.resumeSessionRequested.connect(self._resume_active_session)
        self.landing_page.cachedTrackSelected.connect(self.open_cached_entry)

        # --- Page 1: Centered progress card ---
        progress_page = QWidget()
        pp_outer = QVBoxLayout(progress_page)
        pp_outer.setContentsMargins(24, 24, 24, 24)
        pp_outer.addStretch(1)

        card_row = QHBoxLayout()
        card_row.addStretch(1)
        prog_card = QFrame()
        prog_card.setObjectName("ProgressCard")
        prog_card.setFixedWidth(520)
        pc = QVBoxLayout(prog_card)
        pc.setContentsMargins(28, 26, 28, 24)
        pc.setSpacing(12)

        self.progress_title = QLabel("")
        self.progress_title.setStyleSheet("font-size: 16px; font-weight: 700; color: #ffffff;")
        self.progress_label = QLabel("Starting...")
        self.progress_label.setStyleSheet("font-size: 12px; color: #9ba3b8;")
        self.progress_bar = QProgressBar()
        self.progress_bar.setTextVisible(False)

        cancel_row = QHBoxLayout()
        self.progress_pct = QLabel("")
        self.progress_pct.setStyleSheet(
            'font-family: "Cascadia Mono", "Consolas", monospace; font-size: 12px; color: #818cf8;'
        )
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("GhostButton")
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.clicked.connect(self._cancel_separation)
        cancel_row.addWidget(self.progress_pct)
        cancel_row.addStretch(1)
        cancel_row.addWidget(self.cancel_btn)

        pc.addWidget(self.progress_title)
        pc.addWidget(self.progress_label)
        pc.addWidget(self.progress_bar)
        pc.addSpacing(4)
        pc.addLayout(cancel_row)

        card_row.addWidget(prog_card)
        card_row.addStretch(1)
        pp_outer.addLayout(card_row)
        pp_outer.addStretch(1)

        # --- Page 2: Studio Mixer ---
        mixer_page = QWidget()
        mp_lay = QVBoxLayout(mixer_page)
        mp_lay.setContentsMargins(18, 14, 18, 10)
        mp_lay.setSpacing(12)

        # Mixer sub-header
        mixer_hdr = QWidget()
        mixer_hdr.setObjectName("MixerHeader")
        mh = QHBoxLayout(mixer_hdr)
        mh.setContentsMargins(2, 0, 2, 0)
        mh.setSpacing(8)

        self.title_label = QLabel("")
        self.title_label.setObjectName("TitleLabel")
        self.model_badge = QLabel("")
        self.model_badge.setObjectName("MetaBadge")
        self.stems_badge = QLabel("")
        self.stems_badge.setObjectName("MetaBadge")

        self.reset_mix_btn = QPushButton("Reset Mix")
        self.reset_mix_btn.setObjectName("GhostButton")
        self.reset_mix_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.reset_mix_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reset_mix_btn.clicked.connect(self._reset_mix)

        self.resplit_btn = QPushButton("Re-split")
        self.resplit_btn.setObjectName("GhostButton")
        self.resplit_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.resplit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.resplit_btn.clicked.connect(self._resplit)

        mh.addWidget(self.title_label)
        mh.addSpacing(4)
        mh.addWidget(self.model_badge)
        mh.addWidget(self.stems_badge)
        mh.addStretch(1)
        mh.addWidget(self.reset_mix_btn)
        mh.addWidget(self.resplit_btn)
        mp_lay.addWidget(mixer_hdr)

        self.tracks_container = QWidget()
        self.tracks_layout = QVBoxLayout(self.tracks_container)
        self.tracks_layout.setSpacing(8)
        self.tracks_layout.setContentsMargins(0, 0, 4, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.tracks_container)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        mp_lay.addWidget(scroll, 1)

        # --- Page 3: Bandle Game ---
        self.bandle_page = BandlePage()
        self.bandle_page.guessSubmitted.connect(self._on_bandle_guess)
        self.bandle_page.skipRequested.connect(self._on_bandle_skip)
        self.bandle_page.giveUpRequested.connect(self._on_bandle_give_up)
        self.bandle_page.nextRoundRequested.connect(self._start_next_bandle_round)
        self.bandle_page.openInMixerRequested.connect(self._open_bandle_in_mixer)
        self.bandle_page.stemToggled.connect(self._on_bandle_stem_toggled)
        self.bandle_page.playToggled.connect(self.toggle_play)
        self.bandle_page.restartRequested.connect(lambda: (self._seek_fraction(0.0), self.player.play(), self._update_play_button()))
        self.bandle_page.seekRequested.connect(self._seek_fraction)

        self.stack = QStackedWidget()
        self.stack.addWidget(self.landing_page)  # 0
        self.stack.addWidget(progress_page)      # 1
        self.stack.addWidget(mixer_page)         # 2
        self.stack.addWidget(self.bandle_page)   # 3

        # --- Transport Dock ---
        self.transport_dock = QFrame()
        self.transport_dock.setObjectName("TransportDock")
        self.transport_dock.setFixedHeight(64)

        self.back_btn = QPushButton("−5s")
        self.back_btn.setObjectName("TransportIcon")
        self.back_btn.setFixedSize(36, 30)
        self.back_btn.setToolTip("Seek back 5s (←)")
        self.back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.back_btn.clicked.connect(lambda: self.nudge(-5))

        self.play_btn = QPushButton("▶  Play")
        self.play_btn.setObjectName("PlayButton")
        self.play_btn.setFixedSize(108, 36)
        self.play_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.play_btn.clicked.connect(self.toggle_play)
        self.play_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self.stop_btn = QPushButton("■")
        self.stop_btn.setObjectName("TransportIcon")
        self.stop_btn.setFixedSize(32, 30)
        self.stop_btn.setToolTip("Stop (return to start)")
        self.stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_btn.clicked.connect(self.stop)
        self.stop_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self.fwd_btn = QPushButton("+5s")
        self.fwd_btn.setObjectName("TransportIcon")
        self.fwd_btn.setFixedSize(36, 30)
        self.fwd_btn.setToolTip("Seek forward 5s (→)")
        self.fwd_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fwd_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.fwd_btn.clicked.connect(lambda: self.nudge(5))

        self.cur_time_label = QLabel("0:00")
        self.cur_time_label.setObjectName("TimeLabel")
        self.cur_time_label.setFixedWidth(42)
        self.cur_time_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.seek_slider = QSlider(Qt.Orientation.Horizontal)
        self.seek_slider.setRange(0, 1000)
        self.seek_slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.seek_slider.sliderPressed.connect(lambda: setattr(self, "_scrubbing", True))
        self.seek_slider.sliderReleased.connect(self._on_seek_released)
        self.seek_slider.sliderMoved.connect(self._on_seek_moved)

        self.dur_time_label = QLabel("0:00")
        self.dur_time_label.setObjectName("TimeLabel")
        self.dur_time_label.setFixedWidth(42)

        master_val = int(self.settings.value("master", 90))
        self.master_slider = QSlider(Qt.Orientation.Horizontal)
        self.master_slider.setRange(0, 100)
        self.master_slider.setValue(master_val)
        self.master_slider.setFixedWidth(100)
        self.master_slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.master_slider.valueChanged.connect(self._on_master)

        self.master_label = QLabel(f"{master_val}%")
        self.master_label.setObjectName("TimeLabel")
        self.master_label.setFixedWidth(36)

        transport = QHBoxLayout(self.transport_dock)
        transport.setContentsMargins(18, 0, 18, 0)
        transport.setSpacing(8)
        transport.addWidget(self.back_btn)
        transport.addWidget(self.play_btn)
        transport.addWidget(self.stop_btn)
        transport.addWidget(self.fwd_btn)
        transport.addSpacing(12)
        transport.addWidget(self.cur_time_label)
        transport.addWidget(self.seek_slider, 1)
        transport.addWidget(self.dur_time_label)
        transport.addSpacing(14)
        m_lbl = QLabel("Master")
        m_lbl.setStyleSheet("color: #7d859a; font-size: 11px; font-weight: 600;")
        transport.addWidget(m_lbl)
        transport.addWidget(self.master_slider)
        transport.addWidget(self.master_label)

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(header)
        root.addWidget(self.stack, 1)
        root.addWidget(self.transport_dock)
        self.setCentralWidget(central)
        self.statusBar().showMessage("Ready")

    # ============================================================ navigation
    def show_home(self) -> None:
        if self.worker is not None:
            return
        self._refresh_recent()
        self._refresh_recent_playlists()
        if self._active_mode == "bandle" and self.bandle_session is not None and self.bandle_round is not None:
            self.landing_page.set_active_session(
                self.bandle_session.playlist.name,
                playing=self.player.playing,
                mode="bandle",
            )
        elif self.track is not None:
            self.landing_page.set_active_session(
                self.track.source.name,
                playing=self.player.playing,
                mode="mixer",
            )
        else:
            self.landing_page.set_active_session(None)
        self.stack.setCurrentIndex(PAGE_HOME)
        self.home_tab.setChecked(True)

    def show_mixer(self) -> None:
        if self.worker is not None or self.track is None:
            return
        self.stack.setCurrentIndex(PAGE_MIXER)
        self.mixer_tab.setChecked(True)

    def show_bandle(self) -> None:
        if self.worker is not None or self.bandle_session is None or self.bandle_round is None:
            return
        self.stack.setCurrentIndex(PAGE_BANDLE)
        self.bandle_tab.setChecked(True)

    def _resume_active_session(self) -> None:
        if self._active_mode == "bandle" and self.bandle_round is not None:
            self.show_bandle()
        else:
            self.show_mixer()

    def _refresh_recent(self) -> None:
        self.landing_page.set_recent_entries(self.service.cache.list_entries())

    def _load_recent_playlists(self) -> list[tuple[str, str]]:
        raw = self.settings.value("recent_playlists", "[]")
        try:
            items = json.loads(str(raw))
            return [(str(x[0]), str(x[1])) for x in items if isinstance(x, list) and len(x) == 2]
        except Exception:  # noqa: BLE001
            return []

    def _save_recent_playlist(self, name: str, url: str) -> None:
        items = [(n, u) for n, u in self._load_recent_playlists() if u != url]
        items.insert(0, (name, url))
        self.settings.setValue("recent_playlists", json.dumps(items[:6]))
        self._refresh_recent_playlists()

    def _refresh_recent_playlists(self) -> None:
        self.landing_page.set_recent_playlists(self._load_recent_playlists())

    # ============================================================ state
    def _set_loaded(self, loaded: bool) -> None:
        has_mixer = loaded and self._active_mode == "mixer" and self.track is not None
        has_bandle = self.bandle_session is not None and self.bandle_round is not None
        for w in (self.play_btn, self.stop_btn, self.back_btn, self.fwd_btn, self.seek_slider):
            w.setEnabled(loaded)
        self.export_btn.setEnabled(has_mixer)
        self.export_act.setEnabled(has_mixer)
        self.mixer_tab.setEnabled(has_mixer)
        self.bandle_tab.setEnabled(has_bandle)
        can_resplit = has_mixer and self.track is not None and self.track.source.is_file()
        self.resplit_act.setEnabled(can_resplit)
        self.resplit_btn.setEnabled(can_resplit)
        self.transport_dock.setVisible(loaded)

    def _set_busy(self, busy: bool) -> None:
        self.model_combo.setEnabled(not busy)
        self.device_combo.setEnabled(not busy)
        self.open_act.setEnabled(not busy)
        self.spotify_act.setEnabled(not busy)
        self.bandle_act.setEnabled(not busy)
        self.open_btn.setEnabled(not busy)
        self.home_act.setEnabled(not busy)
        self.home_tab.setEnabled(not busy)
        if busy:
            self.mixer_tab.setEnabled(False)
            self.bandle_tab.setEnabled(False)
        else:
            self.mixer_tab.setEnabled(self._active_mode == "mixer" and self.track is not None)
            self.bandle_tab.setEnabled(self.bandle_session is not None and self.bandle_round is not None)
        self.setAcceptDrops(not busy)

    # ========================================================== opening
    def open_dialog(self) -> None:
        if self.worker is not None:
            return
        start = self.settings.value("last_dir", str(Path.home()))
        exts = " ".join(f"*{e}" for e in READ_EXTENSIONS)
        path, _ = QFileDialog.getOpenFileName(self, "Open audio file", start,
                                              f"Audio files ({exts});;All files (*)")
        if path:
            self.open_file(Path(path))

    def open_file(self, path: Path, force: bool = False) -> None:
        if self.worker is not None:
            return
        self.settings.setValue("last_dir", str(path.parent))
        self._prepare_for_load(path.name)

        model = self.model_combo.currentData()
        device = self.device_combo.currentData()
        self.settings.setValue("model", model)
        self.settings.setValue("device", device)

        self.worker = SeparationWorker(self.service, path, model, device, force=force, parent=self)
        self._start_worker()

    def open_spotify_dialog(self) -> None:
        if self.worker is not None:
            return
        url, ok = QInputDialog.getText(
            self,
            "Load from Spotify",
            "Paste a Spotify track link:",
        )
        if ok and url.strip():
            self.open_spotify_url(url.strip())

    def open_spotify_url(self, url: str) -> None:
        if self.worker is not None:
            return
        from bandlizer.spotify import SpotifyDownloadError, parse_spotify_track_url

        try:
            _, canonical = parse_spotify_track_url(url)
        except SpotifyDownloadError as exc:
            QMessageBox.warning(self, "Invalid Spotify link", str(exc))
            return

        self.landing_page.clear_spotify_input()
        self._prepare_for_load("Loading track...")
        self.progress_label.setText("Fetching track info...")

        model = self.model_combo.currentData()
        device = self.device_combo.currentData()
        self.settings.setValue("model", model)
        self.settings.setValue("device", device)

        self.worker = SpotifySeparationWorker(self.service, canonical, model, device, parent=self)
        self.worker.titleChanged.connect(self.progress_title.setText)
        self._start_worker()

    def open_cached_entry(self, entry: CacheEntry) -> None:
        if self.worker is not None:
            return
        self._prepare_for_load(entry.source_name)
        self.cancel_btn.setEnabled(False)
        self.worker = CacheLoadWorker(self.service, entry, device=self.device_combo.currentData(), parent=self)
        self._start_worker()

    def _prepare_for_load(self, display_name: str) -> None:
        self.player.close()
        self._clear_tracks()
        self._set_loaded(False)
        self._set_busy(True)
        self.progress_title.setText(display_name)
        self.progress_label.setText("Starting...")
        self.progress_pct.setText("")
        self.progress_bar.setRange(0, 0)
        self.cancel_btn.setEnabled(True)
        self.stack.setCurrentIndex(PAGE_PROGRESS)

    def _start_worker(self) -> None:
        assert self.worker is not None
        self.worker.progress.connect(self._on_progress)
        self.worker.succeeded.connect(self._on_separated)
        self.worker.failed.connect(self._on_failed)
        self.worker.cancelled.connect(self._on_cancelled)
        self.worker.finished.connect(self._on_worker_finished)
        self.worker.start()

    def _resplit(self) -> None:
        if self.track is not None and self.track.source.is_file():
            self.open_file(self.track.source, force=True)

    def _reset_mix(self) -> None:
        for strip in self.strips:
            strip.reset()

    def _on_progress(self, fraction, message: str) -> None:
        self.progress_label.setText(message)
        self.statusBar().showMessage(message)
        if fraction is None:
            self.progress_bar.setRange(0, 0)
            self.progress_pct.setText("")
        else:
            self.progress_bar.setRange(0, 1000)
            self.progress_bar.setValue(int(fraction * 1000))
            self.progress_pct.setText(f"{fraction * 100:.0f}%")

    def _on_separated(self, track: LoadedTrack) -> None:
        self._active_mode = "mixer"
        self.bandle_round = None
        self.bandle_prepared = None
        self.track = track
        self.mixer = Mixer(track.stems, track.names, track.sample_rate)
        self.mixer.set_master(self.master_slider.value() / 100.0)
        all_peaks = [compute_peaks(s) for s in track.stems]
        reference = max((float(p.max()) for p in all_peaks), default=0.0)
        for i, name in enumerate(track.names):
            strip = TrackStrip(i, name, all_peaks[i], reference, tags=track.stem_tags.get(name))
            strip.muteToggled.connect(self._on_mute)
            strip.soloRequested.connect(self._on_solo)
            strip.volumeChanged.connect(lambda idx, v: self.mixer and self.mixer.set_volume(idx, v))
            strip.seekRequested.connect(self._seek_fraction)
            self.tracks_layout.addWidget(strip)
            self.strips.append(strip)
        self.tracks_layout.addStretch(1)
        try:
            self.player.load(self.mixer)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Audio output", f"Could not open audio device:\n{exc}")

        self.title_label.setText(track.source.name)
        self.model_badge.setText(track.model)
        self.stems_badge.setText(f"{len(track.names)} stems · {fmt_time(self.mixer.duration)}")
        self.dur_time_label.setText(fmt_time(self.mixer.duration))
        self.cur_time_label.setText("0:00")

        self._set_loaded(True)
        self._refresh_recent()
        self.landing_page.set_active_session(track.source.name, playing=False)
        self.stack.setCurrentIndex(PAGE_MIXER)
        self.mixer_tab.setChecked(True)

        src = ("loaded from cache" if track.from_cache
               else f"separated on {track.device or 'device'}")
        self.statusBar().showMessage(f"Ready - {src} in {track.elapsed:.1f}s")

    def _on_failed(self, message: str) -> None:
        self.stack.setCurrentIndex(PAGE_HOME)
        self.home_tab.setChecked(True)
        self.landing_page.set_active_session(None)
        self.statusBar().showMessage("Separation failed")
        QMessageBox.critical(self, "Separation failed", message)

    def _on_cancelled(self) -> None:
        self.stack.setCurrentIndex(PAGE_HOME)
        self.home_tab.setChecked(True)
        self.landing_page.set_active_session(None)
        self.statusBar().showMessage("Separation cancelled")

    def _on_worker_finished(self) -> None:
        if self.worker is not None:
            self.worker.deleteLater()
            self.worker = None
        self._set_busy(False)
        if self._pending_bandle_start:
            self._pending_bandle_start = False
            self._start_next_bandle_round()

    def _cancel_separation(self) -> None:
        if self.worker is not None:
            self.worker.cancel()
            self.cancel_btn.setEnabled(False)
            self.progress_label.setText("Cancelling...")

    def _clear_tracks(self) -> None:
        self.track = None
        self.mixer = None
        self.strips.clear()
        while self.tracks_layout.count():
            item = self.tracks_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.seek_slider.setValue(0)
        self.cur_time_label.setText("0:00")
        self.dur_time_label.setText("0:00")
        self._update_play_button()

    # =========================================================== Bandle
    def open_bandle_dialog(self) -> None:
        if self.worker is not None:
            return
        url, ok = QInputDialog.getText(
            self,
            "Play Bandle",
            "Paste a public Spotify, Deezer, Apple Music, or YouTube playlist link:",
        )
        if ok and url.strip():
            self.start_bandle_playlist(url.strip())

    def start_bandle_playlist(self, url: str) -> None:
        if self.worker is not None:
            return
        self.landing_page.clear_playlist_input()
        self._prepare_for_load("Bandle Mode")
        self.progress_label.setText("Loading playlist...")
        self.bandle_round = None
        self.bandle_prepared = None

        w = PlaylistLoadWorker(url, parent=self)
        w.progress.connect(self._on_progress)
        w.succeeded.connect(self._on_playlist_loaded)
        w.failed.connect(self._on_failed)
        w.cancelled.connect(self._on_cancelled)
        w.finished.connect(self._on_worker_finished)
        self.worker = w
        w.start()

    def _on_playlist_loaded(self, playlist: PlaylistData, thumb_bytes: bytes | None) -> None:
        self._save_recent_playlist(playlist.name, playlist.url)
        self.bandle_session = BandleSession(playlist)
        self.bandle_page.set_playlist_header(self.bandle_session, thumb_bytes)
        self.statusBar().showMessage(f"Loaded playlist '{playlist.name}' ({len(playlist.tracks)} songs)")
        # Start the first round cleanly right after PlaylistLoadWorker finishes
        self._pending_bandle_start = True

    def _start_next_bandle_round(self) -> None:
        if self.worker is not None or self.bandle_session is None:
            return
        self._prepare_for_load(f"Bandle  ·  {self.bandle_session.playlist.name}")
        self.progress_label.setText("Picking a mystery track...")
        self.bandle_round = None
        self.bandle_prepared = None

        model = self.model_combo.currentData()
        device = self.device_combo.currentData()
        self.settings.setValue("model", model)
        self.settings.setValue("device", device)

        candidates = self.bandle_session.pick_candidates(limit=6)
        w = BandleRoundWorker(self.service, candidates, model, device, parent=self)
        w.progress.connect(self._on_progress)
        w.succeeded.connect(self._on_bandle_round_ready)
        w.failed.connect(self._on_failed)
        w.cancelled.connect(self._on_cancelled)
        w.finished.connect(self._on_worker_finished)
        self.worker = w
        w.start()

    def _on_bandle_round_ready(self, prepared: BandlePreparedRound) -> None:
        assert self.bandle_session is not None
        self._active_mode = "bandle"
        self.bandle_prepared = prepared
        self.bandle_session.mark_played(prepared.track)

        loaded = prepared.loaded
        b_names, b_stems, stage_order = prepare_bandle_stems(loaded.names, loaded.stems, loaded.sample_rate)
        self.bandle_round = BandleRound(
            prepared.track,
            b_names,
            stage_order,
            playlist_tracks=self.bandle_session.playlist.tracks,
        )

        self.mixer = Mixer(b_stems, b_names, loaded.sample_rate)
        self.mixer.set_master(self.master_slider.value() / 100.0)
        self._bandle_audible = set(self.bandle_round.unlocked_stem_indices)
        self._apply_bandle_mutes()

        try:
            self.player.load(self.mixer)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Audio output", f"Could not open audio device:\n{exc}")

        self.dur_time_label.setText(fmt_time(self.mixer.duration))
        self.cur_time_label.setText("0:00")
        self.bandle_page.start_round(self.bandle_round, b_stems, loaded.stem_tags, prepared.cover_bytes)
        self._set_loaded(True)
        self.stack.setCurrentIndex(PAGE_BANDLE)
        self.bandle_tab.setChecked(True)
        self.statusBar().showMessage(
            f"Bandle ready — Stage 1/{self.bandle_round.total_stages} "
            f"({self.bandle_round.current_stage_stem.title()})"
        )
        # Auto-play the first instrument immediately!
        self.player.play()
        self._update_play_button()

    def _apply_bandle_mutes(self) -> None:
        if self.mixer is None:
            return
        for i in range(len(self.mixer.tracks)):
            self.mixer.set_muted(i, i not in self._bandle_audible)

    def _on_bandle_stem_toggled(self, stem_idx: int, audible: bool) -> None:
        if self.bandle_round is None or self.mixer is None:
            return
        if stem_idx not in self.bandle_round.revealed_stage_indices:
            return
        if audible:
            self._bandle_audible.add(stem_idx)
        else:
            self._bandle_audible.discard(stem_idx)
        self._apply_bandle_mutes()
        self.bandle_page.refresh_round_state(self._bandle_audible)

    def _sync_after_bandle_action(self, was_finished: bool) -> None:
        assert self.bandle_round is not None and self.bandle_session is not None
        self._bandle_audible = set(self.bandle_round.unlocked_stem_indices)
        self._apply_bandle_mutes()
        if self.bandle_round.finished and not was_finished:
            self.bandle_session.record_result(self.bandle_round.won)
            self.bandle_page.update_stats(self.bandle_session)
            self.statusBar().showMessage(
                f"{'Solved!' if self.bandle_round.won else 'Revealed:'} {self.bandle_round.answer.display}"
            )
        else:
            self.statusBar().showMessage(
                f"Unlocked {self.bandle_round.current_stage_stem.title()} "
                f"(Stage {self.bandle_round.unlocked_count}/{self.bandle_round.total_stages})"
            )
        self.bandle_page.refresh_round_state(self._bandle_audible)
        # Restart the 30s preview from 0:00 so you hear the newly unlocked instrument cleanly
        self.player.seek_seconds(0.0)
        self.player.play()
        self._update_play_button()

    def _on_bandle_guess(self, text: str) -> None:
        if self.bandle_round is None or self.bandle_round.finished:
            return
        was_finished = self.bandle_round.finished
        self.bandle_round.submit_guess(text)
        self._sync_after_bandle_action(was_finished)

    def _on_bandle_skip(self) -> None:
        if self.bandle_round is None or self.bandle_round.finished:
            return
        was_finished = self.bandle_round.finished
        self.bandle_round.skip()
        self._sync_after_bandle_action(was_finished)

    def _on_bandle_give_up(self) -> None:
        if self.bandle_round is None or self.bandle_round.finished:
            return
        was_finished = self.bandle_round.finished
        self.bandle_round.give_up()
        self._sync_after_bandle_action(was_finished)

    def _open_bandle_in_mixer(self) -> None:
        if self.bandle_prepared is None:
            return
        loaded = self.bandle_prepared.loaded
        self.player.close()
        self._clear_tracks()
        self._on_separated(loaded)

    # ======================================================== transport
    def toggle_play(self) -> None:
        if self.mixer is None:
            return
        self.player.toggle()
        self._update_play_button()

    def stop(self) -> None:
        self.player.stop()
        self._update_play_button()

    def _update_play_button(self) -> None:
        self.play_btn.setText("❚❚  Pause" if self.player.playing else "▶  Play")
        self.bandle_page.set_playing(self.player.playing)
        if self._active_mode == "bandle" and self.bandle_session is not None and self.bandle_round is not None:
            self.landing_page.set_active_session(
                self.bandle_session.playlist.name, playing=self.player.playing, mode="bandle"
            )
        elif self.track is not None:
            self.landing_page.set_active_session(
                self.track.source.name, playing=self.player.playing, mode="mixer"
            )

    def _on_playback_finished(self) -> None:
        self._update_play_button()

    def _seek_fraction(self, fraction: float) -> None:
        if self.mixer is not None:
            self.player.seek_seconds(fraction * self.mixer.duration)
            self._tick()

    def nudge(self, seconds: float) -> None:
        if self.mixer is not None:
            self.player.seek_seconds(self.player.position_seconds + seconds)
            self._tick()

    def _on_seek_moved(self, value: int) -> None:
        if self.mixer is not None:
            self.cur_time_label.setText(fmt_time(value / 1000 * self.mixer.duration))

    def _on_seek_released(self) -> None:
        self._scrubbing = False
        self._seek_fraction(self.seek_slider.value() / 1000)

    def _on_master(self, value: int) -> None:
        self.settings.setValue("master", value)
        self.master_label.setText(f"{value}%")
        if self.mixer is not None:
            self.mixer.set_master(value / 100.0)

    def _on_mute(self, idx: int, on: bool) -> None:
        if self.mixer:
            self.mixer.set_muted(idx, on)
            self._refresh_audible()

    def _on_solo(self, idx: int) -> None:
        """Unmute the chosen track and force-mute all other tracks."""
        for i, strip in enumerate(self.strips):
            strip.mute_btn.setChecked(i != idx)

    def _refresh_audible(self) -> None:
        if not self.mixer:
            return
        gains = self.mixer.target_gains()
        for strip, g in zip(self.strips, gains):
            strip.set_audible(g > 0)

    def _tick(self) -> None:
        if self.mixer is None:
            return
        pos, dur = self.player.position_seconds, self.mixer.duration
        frac = pos / dur if dur else 0.0
        for s in self.strips:
            s.wave.set_progress(frac)
        if self._active_mode == "bandle":
            self.bandle_page.set_progress(frac)
        if not self._scrubbing:
            self.seek_slider.blockSignals(True)
            self.seek_slider.setValue(int(frac * 1000))
            self.seek_slider.blockSignals(False)
            self.cur_time_label.setText(fmt_time(pos))

    def keyPressEvent(self, e) -> None:
        key = e.key()
        if key == Qt.Key.Key_Space:
            self.toggle_play()
        elif key == Qt.Key.Key_Left:
            self.nudge(-5)
        elif key == Qt.Key.Key_Right:
            self.nudge(5)
        elif key == Qt.Key.Key_Home:
            self._seek_fraction(0)
        elif Qt.Key.Key_1 <= key <= Qt.Key.Key_9:
            i = key - Qt.Key.Key_1
            if i < len(self.strips):
                if e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                    self.strips[i].solo_btn.click()
                else:
                    self.strips[i].mute_btn.toggle()
        else:
            super().keyPressEvent(e)

    # =========================================================== export
    def export_stems(self) -> None:
        if self.track is None or self.mixer is None or self.export_worker is not None:
            return
        fallback = str(self.track.source.parent) if self.track.source.is_file() else str(Path.home())
        default_dir = Path(self.settings.value("export_dir", fallback))
        dlg = ExportDialog(self.track.names, default_dir, self)
        if dlg.exec() != ExportDialog.DialogCode.Accepted:
            return
        stems = {n: self.track.stems[self.track.names.index(n)] for n in dlg.selected_stems()}
        if dlg.include_mix():
            stems["mix"] = self.mixer.mixdown()
        if not stems:
            return
        out_dir = dlg.directory()
        self.settings.setValue("export_dir", str(out_dir))
        job = ExportJob(out_dir, self.track.source.stem, dlg.format(), stems, self.track.sample_rate)
        self.export_worker = ExportWorker(job, self)
        self.export_worker.progress.connect(
            lambda d, t, n: self.statusBar().showMessage(f"Exporting {d + 1 if d < t else t}/{t}: {n}"))
        self.export_worker.succeeded.connect(lambda files: self._on_exported(files, out_dir))
        self.export_worker.failed.connect(lambda m: QMessageBox.critical(self, "Export failed", m))
        self.export_worker.finished.connect(self._on_export_finished)
        self.export_btn.setEnabled(False)
        self.export_worker.start()

    def _on_exported(self, files: list, out_dir: Path) -> None:
        self.statusBar().showMessage(f"Exported {len(files)} file(s) to {out_dir}")
        box = QMessageBox(self)
        box.setWindowTitle("Export complete")
        box.setText(f"Exported {len(files)} file(s) to:\n{out_dir}")
        open_btn = box.addButton("Open folder", QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Ok)
        box.exec()
        if box.clickedButton() is open_btn:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(out_dir)))

    def _on_export_finished(self) -> None:
        if self.export_worker is not None:
            self.export_worker.deleteLater()
            self.export_worker = None
        self.export_btn.setEnabled(self.track is not None)

    # ============================================================ cache
    def _open_cache_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.service.cache.root)))

    def _clear_cache(self) -> None:
        size_mb = self.service.cache.size_bytes() / 1e6
        if QMessageBox.question(self, "Clear cache",
                                f"Delete all cached stems ({size_mb:.0f} MB)?\n"
                                "Currently loaded audio stays in memory.") == QMessageBox.StandardButton.Yes:
            self.service.cache.clear()
            self._refresh_recent()
            self.statusBar().showMessage("Cache cleared")

    def _about(self) -> None:
        QMessageBox.about(self, f"About {APP_NAME}",
                          f"<h3>{APP_NAME} {__version__}</h3>"
                          "<p>Offline stem separation (HTDemucs by Meta AI, MIT licence) "
                          "with synchronized multi-track playback.</p>"
                          f"<p>Cache: {self.service.cache.root}</p>"
                          "<p><b>Shortcuts:</b> Space play/pause · ←/→ seek 5 s · Home start · "
                          "1-9 mute track · Shift+1-9 solo track · Ctrl+H home · Ctrl+O open · Ctrl+E export</p>")

    # ======================================================= drag/drop
    def dragEnterEvent(self, e) -> None:
        if e.mimeData().hasUrls() and any(
            u.toLocalFile().lower().endswith(READ_EXTENSIONS) for u in e.mimeData().urls()
        ):
            self.landing_page.set_drag_active(True)
            e.acceptProposedAction()

    def dragLeaveEvent(self, e) -> None:
        self.landing_page.set_drag_active(False)
        super().dragLeaveEvent(e)

    def dropEvent(self, e) -> None:
        self.landing_page.set_drag_active(False)
        for u in e.mimeData().urls():
            p = u.toLocalFile()
            if p.lower().endswith(READ_EXTENSIONS):
                self.open_file(Path(p))
                break

    def closeEvent(self, e) -> None:
        if self.worker is not None:
            self.worker.cancel()
            self.worker.wait(5000)
        if self.export_worker is not None:
            self.export_worker.wait()
        self.player.close()
        super().closeEvent(e)


def _dispatch_initial_target(win: MainWindow, target: str) -> None:
    p = Path(target)
    if p.is_file():
        win.open_file(p)
        return
    lower = target.lower()
    if any(k in lower for k in ("/playlist/", "/album/", "list=", "spotify:playlist:", "spotify:album:")):
        win.start_bandle_playlist(target)
        return
    if "spotify.com/track/" in lower or lower.startswith("spotify:track:"):
        win.open_spotify_url(target)
        return
    QMessageBox.warning(win, "Could not open target", f"File or URL not recognized:\n{target}")


def run_app(
    argv: list[str],
    *,
    initial_target: str | None = None,
    initial_bandle: str | None = None,
    initial_model: str | None = None,
    initial_device: str | None = None,
) -> int:
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    set_windows_app_id()
    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(build_app_icon())
    app.setStyle("Fusion")
    from bandlizer.ui.theme import apply_dark_theme

    apply_dark_theme(app)
    win = MainWindow()
    if initial_model:
        idx = win.model_combo.findData(initial_model)
        if idx >= 0:
            win.model_combo.setCurrentIndex(idx)
    if initial_device:
        idx = win.device_combo.findData(initial_device)
        if idx >= 0:
            win.device_combo.setCurrentIndex(idx)
    win.show()

    if initial_bandle:
        QTimer.singleShot(0, lambda: win.start_bandle_playlist(initial_bandle))
    elif initial_target:
        QTimer.singleShot(0, lambda: _dispatch_initial_target(win, initial_target))
    else:
        files = [a for a in argv[1:] if Path(a).is_file()]
        if files:
            QTimer.singleShot(0, lambda: win.open_file(Path(files[0])))
    return app.exec()
