"""Dialogs: choosing a recording without writing a settings file by hand."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from eyelabel import matfile
from eyelabel.errors import EyeLabelError
from eyelabel.settings import EYES, Settings

RECORDING_FILTER = "MATLAB recordings (*.mat);;All files (*)"


def suggest_subject_id(recording: Path) -> str:
    """A subject id from the file name: ``CircleMaze_Sub01_02.mat`` gives ``Sub01_02``."""
    stem = recording.stem
    _task, separator, rest = stem.partition("_")
    return rest if separator and rest else stem


class OpenRecordingDialog(QDialog):
    """Recording file, subject id, eye and results folder.

    Everything else (screen size, filter, window length, event types) is taken
    from the settings in use.
    """

    def __init__(
        self, base: Settings, parent: QWidget | None = None, recording: Path | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Open recording")
        self.setMinimumWidth(560)
        self._base = base
        self._settings: Settings | None = None

        self.file_edit = QLineEdit()
        self.file_edit.setPlaceholderText("Recording file (.mat)")
        self.file_edit.editingFinished.connect(self._file_changed)
        browse = QPushButton("Browse\N{HORIZONTAL ELLIPSIS}")
        browse.clicked.connect(self._browse_file)

        self.variable_box = QComboBox()
        self.variable_label = QLabel("Variable")
        self.subject_edit = QLineEdit()
        self.eye_box = QComboBox()
        self.eye_box.addItems(EYES)
        self.eye_box.setCurrentText(base.eye)
        self.results_edit = QLineEdit()
        results_browse = QPushButton("Browse\N{HORIZONTAL ELLIPSIS}")
        results_browse.clicked.connect(self._browse_results)

        form = QFormLayout()
        form.addRow("Recording", _row(self.file_edit, browse))
        form.addRow(self.variable_label, self.variable_box)
        form.addRow("Subject id", self.subject_edit)
        form.addRow("Eye", self.eye_box)
        form.addRow("Results folder", _row(self.results_edit, results_browse))

        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setObjectName("saveFailed")
        explanation = QLabel(
            "Labels are saved in the results folder, in a folder named after the subject id."
        )
        explanation.setObjectName("muted")
        explanation.setWordWrap(True)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Open | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(explanation)
        layout.addWidget(self.note)
        layout.addWidget(buttons)

        self._show_variables([])
        if base.results_root.is_absolute():
            self.results_edit.setText(str(base.results_root))
        start = recording or base.data_file
        if start is not None:
            self.set_file(Path(start))
            if recording is None and base.data_file is not None:
                self.subject_edit.setText(base.subject_id)

    # ------------------------------------------------------------------ fields
    def set_file(self, path: Path) -> None:
        """Fill in what follows from the file: variables, subject id, results folder."""
        self.file_edit.setText(str(path))
        self.note.clear()
        names: list[str] = []
        if path.is_file():
            try:
                names = matfile.variable_names(path)
            except EyeLabelError as exc:
                self.note.setText(str(exc))
        self._show_variables(names)
        self.subject_edit.setText(suggest_subject_id(path))
        if not self._base.results_root.is_absolute():
            self.results_edit.setText(str(path.parent / "Results"))

    def _show_variables(self, names: list[str]) -> None:
        """The variable only has to be chosen when the file holds several."""
        self.variable_box.clear()
        self.variable_box.addItems(names)
        if self._base.data_variable in names:
            self.variable_box.setCurrentText(self._base.data_variable)
        several = len(names) > 1
        self.variable_box.setVisible(several)
        self.variable_label.setVisible(several)

    def _file_changed(self) -> None:
        typed = self.file_edit.text().strip()
        if typed:
            self.set_file(Path(typed))

    def _browse_file(self) -> None:
        folder = str(Path(self.file_edit.text()).parent) if self.file_edit.text() else ""
        name, _ = QFileDialog.getOpenFileName(self, "Recording file", folder, RECORDING_FILTER)
        if name:
            self.set_file(Path(name))

    def _browse_results(self) -> None:
        name = QFileDialog.getExistingDirectory(self, "Results folder", self.results_edit.text())
        if name:
            self.results_edit.setText(name)

    # ------------------------------------------------------------------ result
    def accept(self) -> None:
        """Close only when the values make valid settings."""
        file_text = self.file_edit.text().strip()
        results_text = self.results_edit.text().strip()
        if not file_text or not Path(file_text).is_file():
            self.note.setText("Choose the recording file.")
            return
        if not results_text:
            self.note.setText("Choose the results folder.")
            return
        try:
            self._settings = replace(
                self._base,
                data_file=Path(file_text),
                data_variable=self.variable_box.currentText() or None,
                subject_id=self.subject_edit.text().strip(),
                eye=self.eye_box.currentText(),
                results_root=Path(results_text),
            )
        except EyeLabelError as exc:
            self.note.setText(str(exc))
            return
        super().accept()

    def settings(self) -> Settings:
        """The settings chosen; only after the dialog was accepted."""
        if self._settings is None:
            raise RuntimeError("the dialog was not accepted")
        return self._settings


def _row(edit: QLineEdit, button: QPushButton) -> QWidget:
    holder = QWidget()
    layout = QHBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(edit, 1)
    layout.addWidget(button)
    return holder
