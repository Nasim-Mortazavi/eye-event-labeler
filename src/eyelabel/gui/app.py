"""Start the labelling window."""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from types import TracebackType

from PySide6.QtCore import QEvent, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

from eyelabel.gui import theme
from eyelabel.gui.charts import MainSequenceWindow
from eyelabel.gui.main_window import APP_NAME, MainWindow
from eyelabel.storage import SavedSession

log = logging.getLogger(__name__)


def create_application() -> QApplication:
    """The one QApplication of the process, with the look of this program."""
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    theme.apply_theme(app)
    return app


def run(settings_file: Path | None = None, recording: Path | None = None) -> int:
    """Open the window and stay until it is closed. Returns the exit code."""
    app = create_application()
    window = MainWindow()
    earlier_hook = sys.excepthook
    _show_unexpected_errors(window)
    window.showMaximized()
    # after the window is on screen, so reading a long recording shows progress
    QTimer.singleShot(0, lambda: window.start(settings_file, recording))
    try:
        return app.exec()
    finally:
        sys.excepthook = earlier_hook
        discard(window)


def run_main_sequence(saved: SavedSession, event_types: tuple[str, ...], event_type: str) -> int:
    """Peak speed against amplitude for a saved session, without the labelling window."""
    app = create_application()
    window = MainSequenceWindow()
    info = saved.recording
    window.setWindowTitle(f"{info.subject_id}, {info.eye} eye: peak speed vs amplitude")
    window.set_events(saved.events, event_types, event_type)
    window.show()
    try:
        return app.exec()
    finally:
        discard(window)


def discard(window: QWidget) -> None:
    """Take a closed window apart now, in Qt's own order.

    A window left to the end of the program is taken apart together with Python
    itself, in no particular order, and the plots can then print errors.
    """
    window.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)


def _show_unexpected_errors(window: MainWindow) -> None:
    """A programming error must not close the window without a word."""

    def report(
        kind: type[BaseException], error: BaseException, trace: TracebackType | None
    ) -> None:
        if issubclass(kind, KeyboardInterrupt):
            sys.__excepthook__(kind, error, trace)
            return
        log.error("Unexpected error", exc_info=(kind, error, trace))
        QMessageBox.critical(
            window,
            "Unexpected error",
            f"{kind.__name__}: {error}\n\n"
            "Labels are saved after every change, so nothing labelled so far is lost. "
            "Please report this message.",
        )

    sys.excepthook = report
