"""Bandlizer main window."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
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
from bandlizer.config import DEFAULT_MODEL, MODELS
from bandlizer.playback.mixer import Mixer
from bandlizer.playback.player import Player
from bandlizer.service import LoadedTrack, SeparationService
from bandlizer.ui.export_dialog import ExportDialog
from bandlizer.ui.track_strip import TrackStrip
from bandlizer.ui.workers import ExportJob, ExportWorker, SeparationWorker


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


class DropZone(QLabel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setObjectName("DropZone")
        self.setText(
            "<div style='font-size:22px; font-weight:600'>Drop an MP3 here</div>"
            "<div style='margin-top:8px; color:#9aa0a6'>or use <b>File → Open</b> (Ctrl+O)</div>"
            "<div style='margin-top:18px; color:#7a8088'>Stems are separated locally with HTDemucs "
            "and cached for instant reopening.</div>"
        )


class MainWindow(QMainWindow):
    _finishedFromAudio = Signal()

    def __init__(self, service: SeparationService | None = None):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1100, 640)
        self.setAcceptDrops(True)
        self.settings = QSettings(APP_NAME, APP_NAME)
        self.service = service or SeparationService()
        self.track: LoadedTrack | None = None
        self.mixer: Mixer | None = None
        self.strips: list[TrackStrip] = []
        self.worker: SeparationWorker | None = None
        self.export_worker: ExportWorker | None = None
        self._scrubbing = False

        # audio-thread -> UI thread via queued signal
        self._finishedFromAudio.connect(self._on_playback_finished, Qt.ConnectionType.QueuedConnection)
        self.player = Player(on_finished=self._finishedFromAudio.emit)

        self._build_menu()
        self._build_ui()
        self._set_loaded(False)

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
        self.open_act = QAction("&Open...", self, shortcut=QKeySequence.StandardKey.Open, triggered=self.open_dialog)
        self.export_act = QAction("&Export stems...", self, shortcut=QKeySequence("Ctrl+E"), triggered=self.export_stems)
        self.resplit_act = QAction("Re-run separation (ignore cache)", self, triggered=lambda: self._resplit())
        quit_act = QAction("&Quit", self, shortcut=QKeySequence.StandardKey.Quit, triggered=self.close)
        file_menu.addActions([self.open_act, self.export_act, self.resplit_act])
        file_menu.addSeparator()
        file_menu.addAction(quit_act)

        cache_menu = self.menuBar().addMenu("&Cache")
        cache_menu.addAction(QAction("Open cache folder", self, triggered=self._open_cache_folder))
        cache_menu.addAction(QAction("Clear cache...", self, triggered=self._clear_cache))

        help_menu = self.menuBar().addMenu("&Help")
        help_menu.addAction(QAction("About", self, triggered=self._about))

    def _build_ui(self) -> None:
        # --- top bar: model + device + open
        self.model_combo = QComboBox()
        for name, desc in MODELS.items():
            self.model_combo.addItem(desc, name)
        idx = self.model_combo.findData(self.settings.value("model", DEFAULT_MODEL))
        self.model_combo.setCurrentIndex(max(idx, 0))
        self.model_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self.device_combo = QComboBox()
        for label, value in available_devices():
            self.device_combo.addItem(label, value)
        idx = self.device_combo.findData(self.settings.value("device", "auto"))
        self.device_combo.setCurrentIndex(max(idx, 0))
        self.device_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        open_btn = QPushButton("Open MP3...")
        open_btn.clicked.connect(self.open_dialog)
        open_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.export_btn = QPushButton("Export...")
        self.export_btn.clicked.connect(self.export_stems)
        self.export_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        top = QHBoxLayout()
        top.addWidget(QLabel("Model:"))
        top.addWidget(self.model_combo)
        top.addSpacing(12)
        top.addWidget(QLabel("Device:"))
        top.addWidget(self.device_combo)
        top.addStretch(1)
        top.addWidget(open_btn)
        top.addWidget(self.export_btn)

        self.title_label = QLabel("")
        self.title_label.setObjectName("TitleLabel")

        # --- progress panel (shown while separating)
        self.progress_label = QLabel("")
        self.progress_bar = QProgressBar()
        self.progress_bar.setTextVisible(True)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(self._cancel_separation)
        prog_row = QHBoxLayout()
        prog_row.addWidget(self.progress_bar, 1)
        prog_row.addWidget(self.cancel_btn)
        progress_panel = QWidget()
        pl = QVBoxLayout(progress_panel)
        pl.addStretch(1)
        pl.addWidget(self.progress_label)
        pl.addLayout(prog_row)
        pl.addStretch(1)

        # --- tracks
        self.tracks_container = QWidget()
        self.tracks_layout = QVBoxLayout(self.tracks_container)
        self.tracks_layout.setSpacing(6)
        self.tracks_layout.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.tracks_container)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)

        self.stack = QStackedWidget()
        self.drop_zone = DropZone()
        self.stack.addWidget(self.drop_zone)  # 0
        self.stack.addWidget(progress_panel)  # 1
        self.stack.addWidget(scroll)  # 2

        # --- transport
        self.play_btn = QPushButton("▶  Play")
        self.play_btn.setObjectName("PlayButton")
        self.play_btn.setFixedWidth(110)
        self.play_btn.clicked.connect(self.toggle_play)
        self.play_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.stop_btn = QPushButton("■")
        self.stop_btn.setFixedWidth(40)
        self.stop_btn.setToolTip("Stop (return to start)")
        self.stop_btn.clicked.connect(self.stop)
        self.stop_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self.seek_slider = QSlider(Qt.Orientation.Horizontal)
        self.seek_slider.setRange(0, 1000)
        self.seek_slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.seek_slider.sliderPressed.connect(lambda: setattr(self, "_scrubbing", True))
        self.seek_slider.sliderReleased.connect(self._on_seek_released)
        self.seek_slider.sliderMoved.connect(self._on_seek_moved)
        self.time_label = QLabel("0:00 / 0:00")
        self.time_label.setMinimumWidth(90)

        self.master_slider = QSlider(Qt.Orientation.Horizontal)
        self.master_slider.setRange(0, 100)
        self.master_slider.setValue(int(self.settings.value("master", 90)))
        self.master_slider.setFixedWidth(110)
        self.master_slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.master_slider.valueChanged.connect(self._on_master)

        transport = QHBoxLayout()
        transport.addWidget(self.play_btn)
        transport.addWidget(self.stop_btn)
        transport.addWidget(self.seek_slider, 1)
        transport.addWidget(self.time_label)
        transport.addSpacing(10)
        transport.addWidget(QLabel("Master"))
        transport.addWidget(self.master_slider)

        central = QWidget()
        root = QVBoxLayout(central)
        root.addLayout(top)
        root.addWidget(self.title_label)
        root.addWidget(self.stack, 1)
        root.addLayout(transport)
        self.setCentralWidget(central)
        self.statusBar().showMessage("Ready")

    # ============================================================ state
    def _set_loaded(self, loaded: bool) -> None:
        for w in (self.play_btn, self.stop_btn, self.seek_slider, self.export_btn):
            w.setEnabled(loaded)
        self.export_act.setEnabled(loaded)
        self.resplit_act.setEnabled(loaded)

    def _set_busy(self, busy: bool) -> None:
        self.model_combo.setEnabled(not busy)
        self.device_combo.setEnabled(not busy)
        self.open_act.setEnabled(not busy)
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
        self.player.close()
        self._clear_tracks()
        self._set_loaded(False)
        self._set_busy(True)

        model = self.model_combo.currentData()
        device = self.device_combo.currentData()
        self.settings.setValue("model", model)
        self.settings.setValue("device", device)

        self.title_label.setText(f"<b>{path.name}</b>")
        self.progress_label.setText("Starting...")
        self.progress_bar.setRange(0, 0)
        self.cancel_btn.setEnabled(True)
        self.stack.setCurrentIndex(1)

        self.worker = SeparationWorker(self.service, path, model, device, force=force, parent=self)
        self.worker.progress.connect(self._on_progress)
        self.worker.succeeded.connect(self._on_separated)
        self.worker.failed.connect(self._on_failed)
        self.worker.cancelled.connect(self._on_cancelled)
        self.worker.finished.connect(self._on_worker_finished)
        self.worker.start()

    def _resplit(self) -> None:
        if self.track is not None:
            self.open_file(self.track.source, force=True)

    def _on_progress(self, fraction, message: str) -> None:
        self.progress_label.setText(message)
        self.statusBar().showMessage(message)
        if fraction is None:
            self.progress_bar.setRange(0, 0)  # busy indicator
        else:
            self.progress_bar.setRange(0, 1000)
            self.progress_bar.setValue(int(fraction * 1000))

    def _on_separated(self, track: LoadedTrack) -> None:
        self.track = track
        self.mixer = Mixer(track.stems, track.names, track.sample_rate)
        self.mixer.set_master(self.master_slider.value() / 100.0)
        all_peaks = [compute_peaks(s) for s in track.stems]
        reference = max((float(p.max()) for p in all_peaks), default=0.0)
        for i, name in enumerate(track.names):
            strip = TrackStrip(i, name, all_peaks[i], reference)
            strip.muteToggled.connect(self._on_mute)
            strip.soloToggled.connect(self._on_solo)
            strip.volumeChanged.connect(lambda idx, v: self.mixer and self.mixer.set_volume(idx, v))
            strip.seekRequested.connect(self._seek_fraction)
            self.tracks_layout.addWidget(strip)
            self.strips.append(strip)
        self.tracks_layout.addStretch(1)
        try:
            self.player.load(self.mixer)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Audio output", f"Could not open audio device:\n{exc}")
        self.stack.setCurrentIndex(2)
        self._set_loaded(True)
        src = ("loaded from cache" if track.from_cache
               else f"separated on {track.device or 'device'}")
        self.title_label.setText(
            f"<b>{track.source.name}</b> &nbsp; <span style='color:#9aa0a6'>"
            f"{MODELS.get(track.model, track.model)} · {len(track.names)} stems · "
            f"{fmt_time(self.mixer.duration)}</span>"
        )
        self.statusBar().showMessage(f"Ready - {src} in {track.elapsed:.1f}s")

    def _on_failed(self, message: str) -> None:
        self.stack.setCurrentIndex(0)
        self.title_label.setText("")
        self.statusBar().showMessage("Separation failed")
        QMessageBox.critical(self, "Separation failed", message)

    def _on_cancelled(self) -> None:
        self.stack.setCurrentIndex(0)
        self.title_label.setText("")
        self.statusBar().showMessage("Separation cancelled")

    def _on_worker_finished(self) -> None:
        self.worker.deleteLater()
        self.worker = None
        self._set_busy(False)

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
        self.time_label.setText("0:00 / 0:00")
        self._update_play_button()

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
            self.time_label.setText(f"{fmt_time(value / 1000 * self.mixer.duration)} / {fmt_time(self.mixer.duration)}")

    def _on_seek_released(self) -> None:
        self._scrubbing = False
        self._seek_fraction(self.seek_slider.value() / 1000)

    def _on_master(self, value: int) -> None:
        self.settings.setValue("master", value)
        if self.mixer is not None:
            self.mixer.set_master(value / 100.0)

    def _on_mute(self, idx: int, on: bool) -> None:
        if self.mixer:
            self.mixer.set_muted(idx, on)
            self._refresh_audible()

    def _on_solo(self, idx: int, on: bool) -> None:
        if self.mixer:
            self.mixer.set_soloed(idx, on)
            self._refresh_audible()

    def _refresh_audible(self) -> None:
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
        if not self._scrubbing:
            self.seek_slider.blockSignals(True)
            self.seek_slider.setValue(int(frac * 1000))
            self.seek_slider.blockSignals(False)
            self.time_label.setText(f"{fmt_time(pos)} / {fmt_time(dur)}")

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
                btn = self.strips[i].solo_btn if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else self.strips[i].mute_btn
                btn.toggle()
        else:
            super().keyPressEvent(e)

    # =========================================================== export
    def export_stems(self) -> None:
        if self.track is None or self.mixer is None or self.export_worker is not None:
            return
        default_dir = Path(self.settings.value("export_dir", str(self.track.source.parent)))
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
            self.statusBar().showMessage("Cache cleared")

    def _about(self) -> None:
        QMessageBox.about(self, f"About {APP_NAME}",
                          f"<h3>{APP_NAME} {__version__}</h3>"
                          "<p>Offline stem separation (HTDemucs by Meta AI, MIT licence) "
                          "with synchronized multi-track playback.</p>"
                          f"<p>Cache: {self.service.cache.root}</p>"
                          "<p><b>Shortcuts:</b> Space play/pause · ←/→ seek 5 s · Home start · "
                          "1-9 mute track · Shift+1-9 solo track · Ctrl+O open · Ctrl+E export</p>")

    # ======================================================= drag/drop
    def dragEnterEvent(self, e) -> None:
        if e.mimeData().hasUrls() and any(
            u.toLocalFile().lower().endswith(READ_EXTENSIONS) for u in e.mimeData().urls()
        ):
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:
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


def run_app(argv: list[str]) -> int:
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")
    from bandlizer.ui.theme import apply_dark_theme

    apply_dark_theme(app)
    win = MainWindow()
    win.show()
    files = [a for a in argv[1:] if Path(a).is_file()]
    if files:
        QTimer.singleShot(0, lambda: win.open_file(Path(files[0])))
    return app.exec()
