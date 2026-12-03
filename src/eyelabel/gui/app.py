"""Start the labelling window."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path
from types import TracebackType

from PySide6.QtCore import QEvent, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

from eyelabel.gui import theme
from eyelabel.gui.charts import MainSequenceWindow
from eyelabel.gui.main_window import APP_NAME, MainWindow
from eyelabel.storage import SavedSession

log = logging.getLogger(__name__)

USAGE = "eyelabel-gui [recording.mat] [--settings eyelabel.toml]"
_WINDOWS_APP_ID = "EyeEventLabeler"


def main(argv: Sequence[str] | None = None) -> int:
    """Open the labelling window in this process (``python -m eyelabel.gui``).

    The ``eyelabel-gui`` command ends up here too (see ``eyelabel.gui.windowed``).
    It has no console to print to, so whatever goes wrong before the window is
    up is shown in a message box.
    """
    from eyelabel.cli import find_settings_file  # no Qt in there, and it imports this module

    parser = argparse.ArgumentParser(prog="eyelabel-gui", add_help=False, exit_on_error=False)
    parser.add_argument("recording", nargs="?", type=Path)
    parser.add_argument("--settings", type=Path)
    try:
        args, unknown = parser.parse_known_args(argv)
        problem = f"Not understood: {' '.join(unknown)}" if unknown else None
    except (argparse.ArgumentError, SystemExit) as exc:
        problem = str(exc) if isinstance(exc, argparse.ArgumentError) else "Not understood."
    if problem is not None:
        create_application()
        QMessageBox.warning(None, APP_NAME, f"{problem}\n\nUsage: {USAGE}")
        return 2
    try:
        return run(find_settings_file(args.settings), args.recording)
    except Exception as exc:
        log.exception("The window could not be started")
        create_application()
        QMessageBox.critical(
            None, APP_NAME, f"The program could not start.\n\n{type(exc).__name__}: {exc}"
        )
        return 1


def create_application() -> QApplication:
    """The one QApplication of the process, with the look of this program."""
    if QApplication.instance() is None:
        _name_the_process_on_windows()
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    theme.apply_theme(app)
    return app


def _name_the_process_on_windows() -> None:
    """Its own button and icon on the Windows taskbar, not the ones of Python."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(_WINDOWS_APP_ID)
    except (AttributeError, OSError):  # an old Windows: the window still works
        log.debug("The taskbar identity could not be set")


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
