"""Helpers for the tests that drive the window without a screen.

Mouse clicks and key presses are sent to the real widgets. Dialogs are
replaced by lists, so a test can see what was asked and choose the answer.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from eyelabel.gui import app as gui_app
from eyelabel.gui.main_window import MainWindow

LEFT = Qt.MouseButton.LeftButton
RIGHT = Qt.MouseButton.RightButton


class Window(MainWindow):
    """The window with its dialogs replaced: they are recorded, not shown."""

    def __init__(self) -> None:
        self.shown: list[tuple[str, str, str]] = []
        self.answers: list[bool] = []  # what the next question(s) will be answered
        self.files: list[Path] = []  # what the next file dialog(s) will return
        super().__init__()

    def _confirm(self, title: str, question: str, yes_caption: str) -> bool:
        self.shown.append(("question", title, question))
        return self.answers.pop(0)

    def _inform(self, title: str, message: str) -> None:
        self.shown.append(("information", title, message))

    def _warn(self, title: str, message: str) -> None:
        self.shown.append(("warning", title, message))

    def _pick_file(self, title: str, name_filter: str) -> Path | None:
        return self.files.pop(0) if self.files else None


def own_windows(qapp) -> list:
    """The windows and dialogs of this program that exist (not those inside the plots)."""
    windows = [w for w in qapp.topLevelWidgets() if isinstance(w, (MainWindow, QDialog))]
    return [w for w in windows if w.parent() is None]  # the others go with their parent


def remove_own_windows(qapp) -> None:
    """Close and remove every window a test opened, whatever the test did with it."""
    for window in own_windows(qapp):
        if isinstance(window, Window):
            window.answers = [True, True]  # never hang on a question while closing
        window.close()
        gui_app.discard(window)
    qapp.processEvents()
    assert own_windows(qapp) == []


def plot_point(window: Window, axis: int, time: float) -> QPoint:
    """Where a time lies in one of the plots, in the coordinates of the plot widget."""
    return window.plots.mapFromScene(window.plots.scene_point(axis, time))


def mouse_click(window: Window, axis: int, time: float, button=LEFT) -> None:
    QTest.mouseClick(window.plots.viewport(), button, pos=plot_point(window, axis, time))
    QApplication.processEvents()


def nearest(window: Window, time: float) -> int:
    return int(np.argmin(np.abs(window.session.recording.t - time)))


def select(window: Window, start: float, end: float, axis: int = 0) -> None:
    window.click(start, axis)
    window.click(end, axis)
