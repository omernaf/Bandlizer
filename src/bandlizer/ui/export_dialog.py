"""Dialog to choose which stems to export and in which format."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from bandlizer.audio_io import mp3_supported


class ExportDialog(QDialog):
    def __init__(self, stem_names: list[str], default_dir: Path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Export stems")
        self.setMinimumWidth(460)

        group = QGroupBox("Stems")
        gl = QVBoxLayout(group)
        self.checks: dict[str, QCheckBox] = {}
        for name in stem_names:
            cb = QCheckBox(name.capitalize())
            cb.setChecked(True)
            gl.addWidget(cb)
            self.checks[name] = cb
        self.mix_check = QCheckBox("Current mix (honors mute / solo / volume)")
        gl.addWidget(self.mix_check)

        self.fmt = QComboBox()
        self.fmt.addItem("WAV (16-bit)", "wav")
        self.fmt.addItem("FLAC (16-bit, lossless)", "flac")
        if mp3_supported():
            self.fmt.addItem("MP3", "mp3")

        self.dir_edit = QLineEdit(str(default_dir))
        browse = QPushButton("Browse...")
        browse.clicked.connect(self._browse)
        dir_row = QHBoxLayout()
        dir_row.addWidget(self.dir_edit, 1)
        dir_row.addWidget(browse)

        form = QFormLayout()
        form.addRow("Format:", self.fmt)
        form.addRow("Folder:", dir_row)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Export")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        lay = QVBoxLayout(self)
        lay.addWidget(group)
        lay.addLayout(form)
        lay.addWidget(buttons)

    def _browse(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Export folder", self.dir_edit.text())
        if d:
            self.dir_edit.setText(d)

    # results
    def selected_stems(self) -> list[str]:
        return [n for n, cb in self.checks.items() if cb.isChecked()]

    def include_mix(self) -> bool:
        return self.mix_check.isChecked()

    def format(self) -> str:
        return self.fmt.currentData()

    def directory(self) -> Path:
        return Path(self.dir_edit.text()).expanduser()
