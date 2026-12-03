"""The labelling window.

Python counterpart of ``GUI_eyeEventselection_v12.m``: the same workflow, with
menus, keyboard shortcuts and a status bar. The window holds no rules of its
own; it passes what the person does to the :class:`~eyelabel.session.Session`
and shows the result.
"""

from __future__ import annotations

import html
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEventLoop, Qt, QUrl
from PySide6.QtGui import QAction, QCloseEvent, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from eyelabel import __version__, export
from eyelabel.analysis import close_up
from eyelabel.errors import EyeLabelError, SessionError
from eyelabel.gui import text
from eyelabel.gui.charts import EventPlotWindow, MainSequenceWindow
from eyelabel.gui.dialogs import OpenRecordingDialog
from eyelabel.gui.plots import TraceView
from eyelabel.gui.side_panel import PANEL_WIDTH, SidePanel
from eyelabel.legacy import import_legacy_labels
from eyelabel.session import Outcome, Session
from eyelabel.settings import Settings
from eyelabel.storage import SessionStore, check_matches, read_session, restore_session

log = logging.getLogger(__name__)

APP_NAME = "Eye Event Labeler"
SETTINGS_FILTER = "Settings (*.toml);;All files (*)"
LABELS_FILTER = "MATLAB label files (*.mat);;All files (*)"


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.session: Session | None = None
        self.store: SessionStore | None = None
        self.settings = Settings()
        self.settings_file: Path | None = None
        self._save_failed = False
        self._last_saved: datetime | None = None
        self._label_actions: list[QAction] = []
        self.event_plot: EventPlotWindow | None = None  # made when first asked for
        self.main_sequence: MainSequenceWindow | None = None

        self.resize(1440, 880)
        self._build_central()
        self._build_actions()
        self._build_menus()
        self._build_status_bar()
        self._connect()
        self._refresh()

    # ================================================================== build
    def _build_central(self) -> None:
        self.plots = TraceView()
        self.side = SidePanel()
        side_scroll = QScrollArea()  # on a small screen the panel scrolls instead of being cut
        side_scroll.setWidget(self.side)
        side_scroll.setWidgetResizable(True)
        side_scroll.setFrameShape(QFrame.Shape.NoFrame)
        side_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        side_scroll.setFixedWidth(PANEL_WIDTH)
        labelling = QWidget()
        row = QHBoxLayout(labelling)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self.plots, 1)
        row.addWidget(side_scroll)

        self._stack = QStackedWidget()
        self._stack.addWidget(self._build_welcome())
        self._stack.addWidget(labelling)
        self.setCentralWidget(self._stack)

    def _build_welcome(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title = QLabel(APP_NAME)
        title.setObjectName("welcomeTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        about = QLabel(
            "Label eye-movement events by hand on Tobii gaze recordings.\n"
            "Open a settings file, or choose a recording to start."
        )
        about.setObjectName("muted")
        about.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.welcome_settings_button = QPushButton("Open settings file\N{HORIZONTAL ELLIPSIS}")
        self.welcome_recording_button = QPushButton("Open recording\N{HORIZONTAL ELLIPSIS}")
        for button in (self.welcome_settings_button, self.welcome_recording_button):
            button.setMinimumSize(190, 36)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.welcome_settings_button)
        buttons.addWidget(self.welcome_recording_button)
        buttons.addStretch(1)
        layout.addWidget(title)
        layout.addSpacing(6)
        layout.addWidget(about)
        layout.addSpacing(18)
        layout.addLayout(buttons)
        return page

    def _action(
        self, caption: str, slot, shortcut=None, *, needs_session: bool = True, tip: str = ""
    ) -> QAction:
        action = QAction(caption, self)
        if shortcut is not None:
            action.setShortcut(QKeySequence(shortcut))
        if tip:
            action.setToolTip(tip)
        action.triggered.connect(lambda _checked=False: slot())
        self.addAction(action)  # the shortcut works wherever the keyboard focus is
        if needs_session:
            self._session_actions.append(action)
        return action

    def _build_actions(self) -> None:
        self._session_actions: list[QAction] = []
        key = Qt.Key
        no = {"needs_session": False}
        self.open_settings_action = self._action(
            "Open &settings file\N{HORIZONTAL ELLIPSIS}",
            self.open_settings_file,
            "Ctrl+Shift+O",
            **no,
        )
        self.open_recording_action = self._action(
            "&Open recording\N{HORIZONTAL ELLIPSIS}", self.open_recording, "Ctrl+O", **no
        )
        self.continue_action = self._action(
            "&Continue last session", self.continue_last_session, "Ctrl+L"
        )
        self.import_action = self._action(
            "&Import MATLAB labels\N{HORIZONTAL ELLIPSIS}", self.import_matlab_labels
        )
        self.save_action = self._action("&Save now", self.save_now, "Ctrl+S")
        self.results_action = self._action("Show &results folder", self.show_results_folder)
        self.export_action = self._action("&Export tables", self.export_tables, "Ctrl+E")
        self.exit_action = self._action("E&xit", self.close, "Ctrl+Q", **no)

        self.undo_action = self._action("&Undo", self.undo, "Ctrl+Z")
        self.cancel_action = self._action(
            "&Cancel selection", self.cancel_selection, key.Key_Escape
        )
        self.reviewed_action = QAction("Recording &reviewed", self)
        self.reviewed_action.setCheckable(True)
        self.reviewed_action.setShortcut(QKeySequence("Ctrl+R"))
        self.reviewed_action.triggered.connect(self.set_reviewed)
        self.addAction(self.reviewed_action)
        self._session_actions.append(self.reviewed_action)

        self.next_action = self._action("&Next window", self.next_window, key.Key_Right)
        self.back_action = self._action("&Previous window", self.previous_window, key.Key_Left)
        self.first_action = self._action("&First window", lambda: self.go_to(1), key.Key_Home)
        self.last_action = self._action("&Last window", self.go_to_last, key.Key_End)
        self.go_to_action = self._action(
            "&Go to window\N{HORIZONTAL ELLIPSIS}", self.focus_window_box, "Ctrl+G"
        )

        self.plot_event_action = self._action("&Plot selected event", self.plot_event, "Ctrl+P")
        self.main_sequence_action = self._action(
            "Peak &speed vs amplitude", self.show_main_sequence, "Ctrl+M"
        )

        self.help_action = self._action("&How to label", self.show_help, key.Key_F1, **no)
        self.about_action = self._action(f"&About {APP_NAME}", self.show_about, **no)

    def _build_menus(self) -> None:
        bar = self.menuBar()
        file_menu = bar.addMenu("&File")
        file_menu.addActions([self.open_settings_action, self.open_recording_action])
        file_menu.addSeparator()
        file_menu.addActions([self.continue_action, self.import_action])
        file_menu.addSeparator()
        file_menu.addActions([self.save_action, self.export_action, self.results_action])
        file_menu.addSeparator()
        file_menu.addAction(self.exit_action)

        edit_menu = bar.addMenu("&Edit")
        edit_menu.addActions([self.undo_action, self.cancel_action])
        edit_menu.addSeparator()
        edit_menu.addAction(self.reviewed_action)

        self._label_menu = bar.addMenu("&Label")

        go_menu = bar.addMenu("&Go")
        go_menu.addActions([self.next_action, self.back_action])
        go_menu.addSeparator()
        go_menu.addActions([self.first_action, self.last_action, self.go_to_action])

        analysis_menu = bar.addMenu("&Analysis")
        analysis_menu.addActions([self.plot_event_action, self.main_sequence_action])

        help_menu = bar.addMenu("&Help")
        help_menu.addActions([self.help_action, self.about_action])

    def _build_status_bar(self) -> None:
        bar = self.statusBar()
        bar.setSizeGripEnabled(False)
        self.message_label = QLabel()
        self.readout_label = QLabel()
        self.readout_label.setObjectName("muted")
        self.facts_label = QLabel()
        self.saved_label = QLabel()
        bar.addWidget(self.message_label, 1)
        for label in (self.readout_label, self.facts_label, self.saved_label):
            label.setContentsMargins(12, 0, 4, 0)
            bar.addPermanentWidget(label)

    def _connect(self) -> None:
        self.plots.clicked.connect(self.click)
        self.plots.cancel_requested.connect(self.cancel_selection)
        self.plots.hovered.connect(self._show_readout)
        self.side.label_requested.connect(self.label)
        self.side.back_requested.connect(self.previous_window)
        self.side.next_requested.connect(self.next_window)
        self.side.go_to_requested.connect(self.go_to)
        self.side.undo_requested.connect(self.undo)
        self.side.continue_requested.connect(self.continue_last_session)
        self.side.plot_requested.connect(self.plot_event)
        self.side.export_requested.connect(self.export_tables)
        self.side.reviewed_toggled.connect(self.set_reviewed)
        self.welcome_settings_button.clicked.connect(lambda: self.open_settings_file())
        self.welcome_recording_button.clicked.connect(lambda: self.open_recording())

    def _set_event_types(self, event_types: tuple[str, ...]) -> None:
        """The event buttons, and the Label menu with the number keys."""
        self.side.set_event_types(event_types)
        for action in self._label_actions:
            self.removeAction(action)
            self._session_actions.remove(action)
        self._label_menu.clear()
        self._label_actions = []
        for position, name in enumerate(event_types):
            shortcut = str(position + 1) if position < 9 else None
            action = self._action(name, lambda kind=name: self.label(kind), shortcut)
            self._label_menu.addAction(action)
            self._label_actions.append(action)

    # ================================================================ opening
    def start(self, settings_file: Path | None = None, recording: Path | None = None) -> None:
        """What the command line asked for: a settings file and/or a recording."""
        if settings_file is not None:
            self.open_settings_file(settings_file, recording)
        elif recording is not None:
            self.open_recording(recording)

    def open_settings_file(self, path: Path | None = None, recording: Path | None = None) -> bool:
        """Read a settings file and open its recording (or the one given)."""
        if path is None:
            path = self._pick_file("Open settings file", SETTINGS_FILTER)
            if path is None:
                return False
        try:
            settings = Settings.from_toml(path)
            if recording is not None:
                settings = replace(settings, data_file=recording)
        except EyeLabelError as exc:
            self._warn("Settings not opened", str(exc))
            return False
        return self.open_session(settings, settings_file=Path(path))

    def open_recording(self, recording: Path | None = None) -> bool:
        """Ask for the recording, subject id, eye and results folder, then open."""
        dialog = OpenRecordingDialog(self.settings, self, recording)
        try:
            if dialog.exec() != OpenRecordingDialog.DialogCode.Accepted:
                return False
            chosen = dialog.settings()
        finally:
            dialog.deleteLater()  # a new dialog each time; do not collect the old ones
        return self.open_session(chosen, settings_file=self.settings_file)

    def open_session(self, settings: Settings, settings_file: Path | None = None) -> bool:
        """Load the recording of ``settings`` and start a new, empty session on it."""
        if not self._leave_session():
            return False
        self.message_label.setText("Reading the recording\N{HORIZONTAL ELLIPSIS}")
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        # show the message now; clicks and keys wait until the recording is open
        QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
        try:
            with _collected_warnings() as warnings:
                session = Session.from_settings(settings)
        except EyeLabelError as exc:
            QApplication.restoreOverrideCursor()
            self.message_label.setText("")
            self._warn("Recording not opened", str(exc))
            return False
        QApplication.restoreOverrideCursor()

        self._close_charts()  # they showed the recording that is being left
        self.session = session
        self.settings = settings
        self.settings_file = settings_file
        self.store = SessionStore.for_settings(settings)
        self._save_failed = False
        self._last_saved = None
        self._set_event_types(settings.event_types)

        earlier = self.store.earlier_files()
        if earlier:
            message = (
                f"{len(earlier)} earlier session file(s) for {settings.subject_id}. "
                "Use Continue last session (Ctrl+L) to go on from the latest."
            )
        else:
            message = f"Opened {session.recording.summary()}."
        self._refresh(message)
        if warnings:
            self._inform("Please check", "\n\n".join(warnings))
        return True

    def _leave_session(self) -> bool:
        """Save before the session is replaced or the window closes. False: stay."""
        if self.session is None or self.store is None:
            return True
        if self.session.revision == 0 and not self.store.path.exists():
            return True  # nothing was labelled: leave no empty file behind
        failure = self._save()
        if failure is None:
            return True
        return self._confirm(
            "Labels not saved",
            f"{failure}\n\nLeave anyway? Changes since the last successful save will be lost.",
            "Leave",
        )

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._leave_session():
            self._close_charts()
            event.accept()
        else:
            event.ignore()

    # ============================================================== labelling
    def click(self, time: float, axis: int) -> None:
        """A left click in a plot: start of a selection, or its end."""
        if self.session is not None:
            self._apply(self.session.click(time, axis))

    def cancel_selection(self) -> None:
        if self.session is not None:
            self._apply(self.session.cancel_selection())

    def label(self, event_type: str) -> None:
        if self.session is not None:
            self._apply(self.session.label(event_type))

    def undo(self) -> None:
        if self.session is not None:
            self._apply(self.session.undo())

    def set_reviewed(self, reviewed: bool) -> None:
        if self.session is not None and reviewed != self.session.reviewed:
            self._apply(self.session.set_reviewed(reviewed))

    # ============================================================= navigation
    def next_window(self) -> None:
        if self.session is not None:
            self.session.next_window()
            self._refresh("")

    def previous_window(self) -> None:
        if self.session is not None:
            self.session.previous_window()
            self._refresh("")

    def go_to(self, number: int) -> None:
        """Show a window, counted from 1 as on screen."""
        if self.session is not None:
            self.session.go_to(number - 1)
            self._refresh("")
            self.plots.setFocus()

    def go_to_last(self) -> None:
        if self.session is not None:
            self.go_to(self.session.layout.count)

    def focus_window_box(self) -> None:
        self.side.window_box.setFocus()
        self.side.window_box.selectAll()

    # ================================================================ sessions
    def save_now(self) -> None:
        if self.session is not None:
            failure = self._save()
            self._refresh(failure or f"Saved {self.store.path.name}.")

    def continue_last_session(self) -> None:
        """Load&Jump of V12: take the labels of the latest earlier session."""
        if self.session is None or self.store is None:
            return
        path = self.store.latest_earlier()
        if path is None:
            self._refresh(f"No earlier session for {self.session.recording.subject_id}.")
            return
        try:
            saved = read_session(path)
            check_matches(saved, self.session.recording)
        except EyeLabelError as exc:
            self._refresh("Nothing loaded.")
            self._warn("Session not loaded", str(exc))
            return
        if self.session.events and not self._confirm(
            "Continue last session",
            f"Replace the {len(self.session.events)} label(s) of this session with the "
            f"{len(saved.events)} in {path.name}?",
            "Replace",
        ):
            self._refresh("Load cancelled.")
            return
        try:
            outcome = restore_session(self.session, saved)
        except EyeLabelError as exc:
            self._refresh("Nothing loaded.")
            self._warn("Session not loaded", str(exc))
            return
        self._apply(outcome)

    def import_matlab_labels(self, path: Path | None = None) -> None:
        """Bring in a label file of the MATLAB GUI (V10, V11, V12)."""
        if self.session is None or self.store is None:
            return
        if path is None:
            path = self._pick_file("Import MATLAB labels", LABELS_FILTER)
            if path is None:
                return
        if self.session.events and not self._confirm(
            "Import MATLAB labels",
            f"Replace the {len(self.session.events)} label(s) of this session with the "
            f"labels of {Path(path).name}?",
            "Replace",
        ):
            self._refresh("Import cancelled.")
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            report = import_legacy_labels(path, self.session, self.store)
        except SessionError as exc:  # the labels are in, but the file could not be written
            self._save_failed = True
            self._refresh(str(exc))
            return
        except EyeLabelError as exc:
            self._refresh("Nothing imported.")
            self._warn("Labels not imported", str(exc))
            return
        finally:
            QApplication.restoreOverrideCursor()
        if report.session_file is not None:
            self._save_failed = False
            self._last_saved = datetime.now()
        self._refresh(f"{len(report.labels)} of {report.found} label(s) imported.")
        self._inform("Import MATLAB labels", report.summary())

    def export_tables(self) -> None:
        """Write recordings.csv and events.csv for every recording of the results folder."""
        if self.session is None or self.store is None:
            return
        if self.session.revision > 0 or self.store.path.exists():
            failure = self._save()  # the tables are made from the saved sessions
            if failure is not None:
                self._refresh(failure)
                self._warn("Tables not exported", failure)
                return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            report = export.export_tables(self.settings.results_root)
        except EyeLabelError as exc:
            self._refresh("Nothing exported.")
            self._warn("Tables not exported", str(exc))
            return
        finally:
            QApplication.restoreOverrideCursor()
        self._refresh(report.headline)
        self._inform("Export tables", f"<pre>{html.escape(report.summary(limit=15))}</pre>")

    def show_results_folder(self) -> None:
        if self.store is not None:
            folder = self.store.directory if self.store.directory.is_dir() else None
            if folder is None:
                self._refresh("Nothing has been saved for this subject yet.")
                return
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    # =============================================================== analysis
    def plot_event(self) -> None:
        """Plot of V12: the selection, or else the last label, close up."""
        if self.session is None:
            return
        event = text.shown_event(self.session)
        if event is None:
            self._refresh(text.NOTHING_TO_PLOT)
            return
        if self.event_plot is None:
            self.event_plot = EventPlotWindow(self)
        self.event_plot.show_close_up(
            close_up(self.session.recording, self.session.kinematics, event)
        )
        _bring_up(self.event_plot)

    def show_main_sequence(self) -> None:
        """Peak speed against amplitude for one event type, with a fitted line."""
        if self.session is None:
            return
        if self.main_sequence is None:
            self.main_sequence = MainSequenceWindow(self)
        self.main_sequence.set_events(self.session.events, self.session.settings.event_types)
        _bring_up(self.main_sequence)

    def _update_charts(self) -> None:
        """Analysis windows that are open follow the selection and the labels."""
        session = self.session
        if session is None:
            return
        if self.event_plot is not None and self.event_plot.isVisible():
            event = text.shown_event(session)
            if event is not None and event != self.event_plot.close_up.event:
                self.event_plot.show_close_up(
                    close_up(session.recording, session.kinematics, event)
                )
        if self.main_sequence is not None and self.main_sequence.isVisible():
            self.main_sequence.set_events(session.events, session.settings.event_types)

    def _close_charts(self) -> None:
        for chart in (self.event_plot, self.main_sequence):
            if chart is not None:
                chart.close()
                chart.deleteLater()
        self.event_plot = self.main_sequence = None

    # =================================================================== help
    def show_help(self) -> None:
        self._inform("How to label", text.HOW_TO_LABEL)

    def show_about(self) -> None:
        self._inform(
            f"About {APP_NAME}",
            f"<h3>{APP_NAME} {__version__}</h3>"
            "<p>Hand-labelling of eye-movement events on Tobii gaze recordings.</p>"
            "<p>Python version of the MATLAB eye event selection GUI (V12). Its "
            "measurements are tested against the MATLAB results.</p>",
        )

    # ================================================================ plumbing
    def _apply(self, outcome: Outcome) -> None:
        """Save if the labels changed, then show the new state."""
        message = outcome.message
        if outcome.changed:
            message = self._save() or message
        self._refresh(message)

    def _save(self) -> str | None:
        """Autosave. Never stops the labelling: a failure comes back as a message."""
        try:
            self.store.save(self.session)
        except SessionError as exc:
            self._save_failed = True
            log.error("%s", exc)
            return str(exc)
        self._save_failed = False
        self._last_saved = datetime.now()
        return None

    def _refresh(self, message: str | None = None) -> None:
        session = self.session
        has_session = session is not None
        self._stack.setCurrentIndex(1 if has_session else 0)
        self.plots.show_session(session)
        self.side.refresh(session)
        for action in self._session_actions:
            action.setEnabled(has_session)
        if message is not None:
            self.message_label.setText(message)

        if session is None:
            self.setWindowTitle(APP_NAME)
            self.facts_label.setText("")
            self.saved_label.setText("")
            return
        self.next_action.setEnabled(session.has_next)
        self.back_action.setEnabled(session.has_previous)
        self.first_action.setEnabled(session.has_previous)
        self.last_action.setEnabled(session.has_next)
        self.reviewed_action.setChecked(session.reviewed)
        rec = session.recording
        self.setWindowTitle(f"{rec.subject_id} \N{MIDDLE DOT} {rec.eye} eye \N{EM DASH} {APP_NAME}")
        self.facts_label.setText(
            f"{text.recording_summary(session)}  \N{MIDDLE DOT}  {session.review_status}"
        )
        if self._save_failed:
            self.saved_label.setObjectName("saveFailed")
            self.saved_label.setText("NOT SAVED")
        elif self._last_saved is not None:
            self.saved_label.setObjectName("muted")
            self.saved_label.setText(f"Saved {self._last_saved:%H:%M:%S}")
        else:
            self.saved_label.setObjectName("muted")
            self.saved_label.setText("No changes yet")
        self.saved_label.style().unpolish(self.saved_label)
        self.saved_label.style().polish(self.saved_label)
        self._update_charts()

    def _show_readout(self, sample: int) -> None:
        if self.session is None or sample < 0:
            self.readout_label.setText("")
        else:
            self.readout_label.setText(text.sample_readout(self.session, sample))

    # ----------------------------------------------- dialogs (replaced in tests)
    def _confirm(self, title: str, question: str, yes_caption: str) -> bool:
        box = QMessageBox(QMessageBox.Icon.Question, title, question, parent=self)
        yes = box.addButton(yes_caption, QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        answer = box.clickedButton() is yes
        box.deleteLater()
        return answer

    def _inform(self, title: str, message: str) -> None:
        QMessageBox.information(self, title, message)

    def _warn(self, title: str, message: str) -> None:
        QMessageBox.warning(self, title, message)

    def _pick_file(self, title: str, name_filter: str) -> Path | None:
        folder = ""
        if self.settings_file is not None:
            folder = str(self.settings_file.parent)
        elif self.settings.data_file is not None:
            folder = str(self.settings.data_file.parent)
        name, _ = QFileDialog.getOpenFileName(self, title, folder, name_filter)
        return Path(name) if name else None


def _bring_up(window: QWidget) -> None:
    """Show a window that may be hidden, minimised or behind another one."""
    window.show()
    window.raise_()
    window.activateWindow()


class _WarningCollector(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


@contextmanager
def _collected_warnings() -> Iterator[list[str]]:
    """Warnings logged by the engine while a recording is read, to show the person."""
    collector = _WarningCollector()
    logger = logging.getLogger("eyelabel")
    logger.addHandler(collector)
    try:
        yield collector.messages
    finally:
        logger.removeHandler(collector)
