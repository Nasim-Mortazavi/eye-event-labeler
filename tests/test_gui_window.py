"""The labelling window, driven without a screen.

Mouse clicks and key presses are sent to the real widgets. Dialogs are
replaced by lists, so a test can see what was asked and choose the answer.
"""

from __future__ import annotations

import dataclasses
import sys
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from eyelabel import cli
from eyelabel.gui import app as gui_app
from eyelabel.gui import theme
from eyelabel.gui.dialogs import OpenRecordingDialog, suggest_subject_id
from eyelabel.gui.main_window import APP_NAME, MainWindow
from eyelabel.gui.plots import _set_curve
from eyelabel.session import ReviewStatus, Selection
from eyelabel.settings import Settings
from eyelabel.storage import list_session_files, read_session

from .conftest import REFERENCE_FILE, V11_LABELS_FILE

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


@pytest.fixture(autouse=True)
def no_window_outlives_its_test(qapp):
    """Close and remove every window a test opened, whatever the test did with it."""
    yield
    for window in own_windows(qapp):
        if isinstance(window, Window):
            window.answers = [True, True]  # never hang on a question while closing
        window.close()
        gui_app.discard(window)
    qapp.processEvents()
    assert own_windows(qapp) == []


@pytest.fixture
def empty_window(qapp):
    window = Window()
    window.resize(1300, 820)
    window.show()
    qapp.processEvents()
    return window


@pytest.fixture
def window(empty_window, reference_settings, qapp):
    """The window with the made-up reference recording open (7 windows of 2 s)."""
    assert empty_window.open_session(reference_settings)
    qapp.processEvents()
    return empty_window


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


# -------------------------------------------------------------------- opening
def test_the_window_starts_empty_and_says_what_to_do(empty_window):
    window = empty_window
    assert window.windowTitle() == APP_NAME
    assert window.session is None
    assert window._stack.currentIndex() == 0  # the welcome page
    assert window.open_recording_action.isEnabled()
    assert window.help_action.isEnabled()
    for action in (window.undo_action, window.next_action, window.continue_action):
        assert not action.isEnabled()
    window.label("Saccade")  # nothing open: nothing happens, nothing breaks
    window.next_window()
    window.undo()


def test_opening_a_recording_shows_the_first_window(window):
    assert window._stack.currentIndex() == 1
    assert window.windowTitle() == f"Reference \N{MIDDLE DOT} left eye \N{EM DASH} {APP_NAME}"
    assert window.message_label.text().startswith("Opened Reference, 5 trials, 3270 samples")
    assert "250 Hz" in window.facts_label.text()
    assert "Not started" in window.facts_label.text()
    assert window.saved_label.text() == "No changes yet"
    assert window.side.window_total.text() == "of 7"
    assert not window.side.back_button.isEnabled()
    assert window.side.next_button.isEnabled()
    low, high = window.plots.time_range()
    assert low < 0.0 < 1.996 < high < 2.1  # the first two seconds, with a small margin


def test_one_button_and_one_number_key_per_event_type(window):
    types = window.settings.event_types
    captions = [window.side.event_button(name).text() for name in types]
    assert captions[0] == "Saccade  (1)"
    assert captions[5] == "Noise  (6)"
    assert [action.text() for action in window._label_menu.actions()] == list(types)
    assert [a.shortcut().toString() for a in window._label_menu.actions()] == list("123456")


def test_a_recording_that_cannot_be_read_gives_a_message(empty_window, reference_settings):
    missing = dataclasses.replace(reference_settings, data_file=Path("nothing_here.mat"))
    assert not empty_window.open_session(missing)
    assert empty_window.shown == [
        ("warning", "Recording not opened", "Recording file not found: nothing_here.mat")
    ]
    assert empty_window.session is None
    assert empty_window._stack.currentIndex() == 0


def test_a_warning_from_reading_is_shown_to_the_person(empty_window, tmp_path, reference_settings):
    from scipy.io import loadmat, savemat

    single = tmp_path / "one_variable.mat"
    savemat(str(single), {"CM": loadmat(str(REFERENCE_FILE))["CM"]})
    wrong_name = dataclasses.replace(reference_settings, data_file=single, data_variable="Other")
    assert empty_window.open_session(wrong_name)
    ((kind, title, message),) = empty_window.shown
    assert (kind, title) == ("information", "Please check")
    assert 'holds "CM", the settings ask for "Other"' in message


def test_opening_a_settings_file(empty_window, tmp_path):
    file = tmp_path / "eyelabel.toml"
    lines = ["[subject]", 'id = "Reference"', f'data_file = "{REFERENCE_FILE.as_posix()}"']
    file.write_text("\n".join([*lines, 'data_variable = "CM"', ""]), encoding="utf-8")
    empty_window.files = [file]
    assert empty_window.open_settings_file()
    assert empty_window.settings_file == file
    assert empty_window.store.directory == tmp_path / "Results" / "Reference" / "tmpResults"

    file.write_text("[subject]\nid = 5\n", encoding="utf-8")
    assert not empty_window.open_settings_file(file)
    assert empty_window.shown[-1][:2] == ("warning", "Settings not opened")
    assert empty_window.session.recording.subject_id == "Reference"  # the old one stays open


# ----------------------------------------------------------- mouse and labels
def test_two_mouse_clicks_and_a_button_make_a_label(window):
    mouse_click(window, 0, 0.58)
    assert window.session.pending == Selection(nearest(window, 0.58), None, 0)
    assert window.side.selection_state.text() == "Start 0.580 s"

    mouse_click(window, 0, 0.68)
    assert window.session.pending == Selection(nearest(window, 0.58), nearest(window, 0.68), 0)
    assert "event button" in window.side.selection_hint.text()
    assert window.side.property_values[0].text() == "100.0 ms"  # shown before labelling
    assert window.side.properties_title.text().startswith("Selection")

    QTest.mouseClick(window.side.event_button("Saccade"), LEFT)
    (event,) = window.session.events
    assert (event.type, event.start_index, event.end_index) == (
        "Saccade",
        nearest(window, 0.58),
        nearest(window, 0.68),
    )
    assert window.message_label.text() == "Saccade saved."
    assert window.side.count_text("Saccade") == "1"
    assert window.side.total_label.text() == "1 label in this recording"
    assert window.side.properties_title.text().startswith("Saccade")
    assert window.saved_label.text().startswith("Saved ")
    assert len(read_session(window.store.path).events) == 1  # autosaved at once
    assert "In progress" in window.facts_label.text()


def test_a_click_on_another_plot_is_stored_with_that_plot(window):
    mouse_click(window, 2, 1.0)
    assert window.session.pending.axis == 2
    mouse_click(window, 1, 0.5)  # the end may be clicked in any plot
    assert window.session.pending == Selection(nearest(window, 0.5), nearest(window, 1.0), 2)


def test_right_click_and_escape_cancel_the_selection(window):
    mouse_click(window, 0, 0.5)
    mouse_click(window, 0, 0.9, RIGHT)
    assert window.session.pending is None
    assert window.message_label.text() == "Selection cancelled."

    mouse_click(window, 1, 0.5)
    window.cancel_action.trigger()
    assert window.session.pending is None
    assert window.cancel_action.shortcut().toString() == "Esc"


def test_a_double_click_is_one_point_not_two(window):
    point = plot_point(window, 0, 0.5)
    QTest.mouseClick(window.plots.viewport(), LEFT, pos=point)
    QTest.mouseDClick(window.plots.viewport(), LEFT, pos=point)
    QApplication.processEvents()
    assert window.session.pending is not None
    assert not window.session.pending.is_complete


def test_labels_and_selection_are_drawn_and_redrawn(window):
    assert window.plots.overlay_count() == 0
    window.click(0.5, 0)
    assert window.plots.overlay_count() == 3  # a dashed line in each of the three plots
    window.click(0.6, 0)
    assert window.plots.overlay_count() == 9  # two lines and the black stretch, three times
    window.label("Fixation")
    assert window.plots.overlay_count() == 7  # a band and a line per plot, and the type name
    window.next_window()
    assert window.plots.overlay_count() == 0  # the label lies in the first window
    window.previous_window()
    assert window.plots.overlay_count() == 7


def test_number_keys_label_and_ctrl_z_undoes(window):
    select(window, 0.58, 0.68)
    window._label_actions[1].trigger()  # the key "2"
    assert [event.type for event in window.session.events] == ["Smooth"]
    select(window, 0.58, 0.68)
    window._label_actions[0].trigger()
    assert window.message_label.text() == "Relabelled Smooth as Saccade."
    assert len(window.session.events) == 1

    window.click(1.2, 0)
    window.undo_action.trigger()
    assert window.message_label.text() == "Selection cleared."
    QTest.mouseClick(window.side.undo_button, LEFT)
    assert window.session.events == ()
    assert window.message_label.text().startswith("Removed Saccade at 0.580 s (window 1).")
    assert read_session(window.store.path).events == ()  # the removal is saved too
    window.undo()
    assert window.message_label.text() == "Nothing to undo."
    assert window.undo_action.shortcut().toString() == "Ctrl+Z"


def test_labelling_without_a_selection_only_gives_a_hint(window):
    QTest.mouseClick(window.side.event_button("OKN"), LEFT)
    assert window.message_label.text() == "Select a start and an end point first."
    assert window.session.events == ()
    assert not window.store.path.exists()


# ----------------------------------------------------------------- navigation
def test_next_back_and_the_keys(window):
    QTest.mouseClick(window.side.next_button, LEFT)
    assert window.session.window_number == 2
    assert window.side.back_button.isEnabled()
    low, high = window.plots.time_range()
    assert low < 2.004 < 4.0 < high

    window.last_action.trigger()
    assert window.session.window_number == 7
    assert not window.side.next_button.isEnabled()
    assert not window.next_action.isEnabled()
    window.next_window()  # at the end: stays
    assert window.session.window_number == 7

    window.back_action.trigger()
    assert window.session.window_number == 6
    window.first_action.trigger()
    assert window.session.window_number == 1
    assert not window.back_action.isEnabled()

    shortcuts = {
        action.shortcut().toString()
        for action in (
            window.next_action,
            window.back_action,
            window.first_action,
            window.last_action,
            window.go_to_action,
        )
    }
    assert shortcuts == {"Right", "Left", "Home", "End", "Ctrl+G"}


def test_arrow_keys_reach_the_window_from_the_plots(window, qapp):
    window.activateWindow()
    window.plots.setFocus()
    qapp.processEvents()
    QTest.keyClick(window.plots, Qt.Key.Key_Right)
    qapp.processEvents()
    if window.session.window_number == 1:
        pytest.skip("this platform does not deliver shortcuts to a window without a screen")
    assert window.session.window_number == 2
    QTest.keyClick(window.plots, Qt.Key.Key_Left)
    assert window.session.window_number == 1


def test_typing_a_window_number_goes_there(window):
    window.side.window_box.setValue(5)
    assert window.session.window_number == 5
    assert window.side.window_box.value() == 5
    window.go_to(99)
    assert window.session.window_number == 7
    assert window.side.window_box.value() == 7
    window.focus_window_box()
    assert window.side.window_box.hasFocus() or not window.isActiveWindow()


def test_a_selection_can_cross_a_window_edge(window):
    window.click(1.9, 0)
    window.next_window()
    window.click(2.2, 0)
    window.label("Smooth")
    event = window.session.events[0]
    assert (event.start_time, event.end_time) == pytest.approx((1.9, 2.2), abs=0.005)
    assert window.plots.overlay_count() == 7  # drawn in window 2 ...
    window.previous_window()
    assert window.plots.overlay_count() == 7  # ... and in window 1


def test_the_values_under_the_mouse_are_shown(window):
    window.plots.hovered.emit(nearest(window, 1.0))
    assert window.readout_label.text().startswith("t 1.000 s    x ")
    window.plots.hovered.emit(-1)
    assert window.readout_label.text() == ""

    QTest.mouseMove(window.plots.viewport(), plot_point(window, 1, 0.5))
    QApplication.processEvents()
    if window.readout_label.text():  # mouse moves are not delivered on every platform
        assert window.readout_label.text().startswith("t 0.500 s")


# --------------------------------------------------------------------- review
def test_marking_the_recording_as_reviewed(window):
    window.side.reviewed_box.setChecked(True)
    assert window.session.review_status is ReviewStatus.REVIEWED
    assert window.message_label.text() == "Recording marked as reviewed."
    assert window.reviewed_action.isChecked()
    assert window.side.status_label.text() == "Reviewed"
    assert read_session(window.store.path).review_status is ReviewStatus.REVIEWED

    select(window, 0.58, 0.68)
    window.label("Saccade")  # a change after the mark takes the mark away
    assert not window.side.reviewed_box.isChecked()
    assert window.side.status_label.text() == "In progress"
    assert "no longer marked as reviewed" in window.message_label.text()

    window.reviewed_action.trigger()
    assert window.session.reviewed
    window.reviewed_action.trigger()
    assert not window.session.reviewed
    assert window.message_label.text() == "Review mark removed."


# ------------------------------------------------------------------- sessions
def labelled_and_closed(window: Window, qapp) -> Path:
    """Label two events on window 3, close the window, return the session file."""
    select(window, 0.58, 0.68)
    window.label("Saccade")
    window.go_to(3)
    select(window, 4.5, 4.9, axis=1)
    window.label("Fixation")
    path = window.store.path
    window.close()
    qapp.processEvents()
    return path


def reopened(reference_settings, qapp) -> Window:
    window = Window()
    window.show()
    assert window.open_session(reference_settings)
    qapp.processEvents()
    return window


def test_closing_saves_and_the_next_launch_continues(window, reference_settings, qapp):
    first_file = labelled_and_closed(window, qapp)
    assert read_session(first_file).current_window == 3

    again = reopened(reference_settings, qapp)
    try:
        assert again.message_label.text().startswith("1 earlier session file(s) for Reference.")
        assert again.session.events == ()
        QTest.mouseClick(again.side.continue_button, LEFT)
        assert [event.type for event in again.session.events] == ["Saccade", "Fixation"]
        assert again.session.window_number == 3  # back where the work stopped
        assert again.message_label.text() == f"Loaded 2 label(s) from {first_file.name}."
        assert again.shown == []  # nothing to replace: no question asked
        assert again.store.path != first_file
        assert len(read_session(again.store.path).events) == 2  # this launch's own file
        assert again.continue_action.shortcut().toString() == "Ctrl+L"
    finally:
        again.close()


def test_continuing_asks_before_replacing_labels(window, reference_settings, qapp):
    first_file = labelled_and_closed(window, qapp)
    again = reopened(reference_settings, qapp)
    try:
        select(again, 1.38, 1.47)
        again.label("Noise")
        again.answers = [False]
        again.continue_last_session()
        assert again.shown == [
            (
                "question",
                "Continue last session",
                f"Replace the 1 label(s) of this session with the 2 in {first_file.name}?",
            )
        ]
        assert again.message_label.text() == "Load cancelled."
        assert [event.type for event in again.session.events] == ["Noise"]

        again.answers = [True]
        again.continue_last_session()
        assert [event.type for event in again.session.events] == ["Saccade", "Fixation"]
    finally:
        again.close()


def test_continuing_without_an_earlier_session(window):
    window.continue_last_session()
    assert window.message_label.text() == "No earlier session for Reference."


def test_a_session_of_another_recording_is_not_loaded(window, reference_settings, qapp):
    labelled_and_closed(window, qapp)
    right_eye = dataclasses.replace(reference_settings, eye="right")
    again = reopened(right_eye, qapp)
    try:
        again.continue_last_session()
        ((kind, title, message),) = again.shown
        assert (kind, title) == ("warning", "Session not loaded")
        assert "labelled on the left eye, this is the right eye" in message
        assert again.session.events == ()
    finally:
        again.close()


def test_closing_without_labelling_leaves_no_file(window, qapp):
    window.next_window()
    window.click(2.5, 0)
    directory = window.store.directory
    window.close()
    qapp.processEvents()
    assert list_session_files(directory) == []


def test_save_now_and_the_results_folder(window):
    window.show_results_folder()
    assert window.message_label.text() == "Nothing has been saved for this subject yet."
    window.save_action.trigger()
    assert window.message_label.text() == f"Saved {window.store.path.name}."
    assert window.store.path.exists()


def test_a_failed_autosave_is_shown_and_does_not_stop_the_work(window, monkeypatch, qapp):
    def refuse(source, target):
        raise PermissionError("the disk is locked")

    monkeypatch.setattr("eyelabel.storage.os.replace", refuse)
    monkeypatch.setattr("eyelabel.storage.time.sleep", lambda seconds: None)
    select(window, 0.58, 0.68)
    window.label("Saccade")
    assert window.message_label.text().startswith("AUTOSAVE FAILED")
    assert window.saved_label.text() == "NOT SAVED"
    assert len(window.session.events) == 1  # the label is kept in the window

    window.answers = [False]  # "Leave anyway?" - no
    window.close()
    qapp.processEvents()
    assert window.isVisible()
    assert window.shown[-1][:2] == ("question", "Labels not saved")

    monkeypatch.undo()  # the disk works again
    select(window, 1.38, 1.47)
    window.label("Saccade")
    assert window.saved_label.text().startswith("Saved ")
    assert len(read_session(window.store.path).events) == 2


def test_opening_another_recording_saves_the_current_one(window, reference_settings):
    select(window, 0.58, 0.68)
    window.label("Saccade")
    window.go_to(4)
    first_file = window.store.path
    other = dataclasses.replace(reference_settings, subject_id="Second")
    assert window.open_session(other)
    assert read_session(first_file).current_window == 4
    assert window.session.events == ()
    assert window.store.directory.parent.name == "Second"
    assert window.side.count_text("Saccade") == "0"


# --------------------------------------------------------------------- import
def test_importing_matlab_labels_from_the_menu(window):
    window.files = [V11_LABELS_FILE]
    window.import_action.trigger()
    assert len(window.session.events) == 8
    assert window.session.window_number == 5
    assert window.message_label.text() == "8 of 11 label(s) imported."
    ((kind, title, message),) = window.shown
    assert (kind, title) == ("information", "Import MATLAB labels")
    assert "1 saved more than once: kept once" in message
    assert window.side.count_text("Saccade") == "3"
    assert window.saved_label.text().startswith("Saved ")
    assert len(read_session(window.store.path).events) == 8


def test_importing_asks_before_replacing_and_reports_wrong_files(window):
    select(window, 0.58, 0.68)
    window.label("Saccade")
    window.answers = [False]
    window.import_matlab_labels(V11_LABELS_FILE)
    assert window.message_label.text() == "Import cancelled."
    assert len(window.session.events) == 1

    window.answers = [True]
    window.import_matlab_labels(REFERENCE_FILE)  # a recording, not a label file
    assert window.shown[-1][:2] == ("warning", "Labels not imported")
    assert len(window.session.events) == 1  # nothing was replaced

    window.import_matlab_labels()  # the file dialog was cancelled
    assert len(window.session.events) == 1


# ---------------------------------------------------------------------- other
def test_help_and_about(empty_window):
    empty_window.help_action.trigger()
    empty_window.about_action.trigger()
    assert [title for _kind, title, _text in empty_window.shown] == [
        "How to label",
        f"About {APP_NAME}",
    ]
    assert empty_window.help_action.shortcut().toString() == "F1"


def test_event_types_from_the_settings_get_buttons_and_colours(empty_window, reference_settings):
    custom = dataclasses.replace(reference_settings, event_types=("Saccade", "Blink", "PSO"))
    assert empty_window.open_session(custom)
    assert empty_window.side.event_button("Blink").text() == "Blink  (2)"
    assert [action.text() for action in empty_window._label_menu.actions()] == list(
        custom.event_types
    )
    assert theme.event_color("Saccade", custom.event_types) == theme.EVENT_COLORS["Saccade"]
    assert theme.event_color("Blink", custom.event_types) == theme.EXTRA_EVENT_COLORS[0]
    assert theme.event_color("PSO", custom.event_types) == theme.EXTRA_EVENT_COLORS[1]
    assert theme.tint((0, 153, 0)) == (153, 214, 153)  # V12: col + (1 - col) * 0.6


def test_curves_join_neighbours_only_and_never_across_a_gap(qapp):
    import pyqtgraph as pg

    curve = pg.PlotDataItem()
    t = np.arange(8.0)
    values = np.array([1.0, 2.0, np.nan, 4.0, 5.0, 6.0, np.nan, np.nan])
    gap_after = np.array([False, False, False, False, True, False, False, False])
    _set_curve(curve, t, values, gap_after)
    x, y = curve.getData()
    assert list(x) == [0, 1, 3, 4, 5]  # invalid samples are not drawn
    assert list(y) == [1, 2, 4, 5, 6]
    # 0-1 joined, 1|3 apart (a sample is missing), 3-4 joined, 4|5 apart (time gap)
    assert list(curve.opts["connect"]) == [1, 0, 1, 0, 0]
    _set_curve(curve, t, np.full(8, np.nan), gap_after)
    assert curve.getData()[0] is None or len(curve.getData()[0]) == 0


# --------------------------------------------------------- open-recording dialog
def test_subject_id_is_suggested_from_the_file_name():
    assert suggest_subject_id(Path("CircleMaze_Sub01_02.mat")) == "Sub01_02"
    assert suggest_subject_id(Path("CircleMaze_Sub02.mat")) == "Sub02"
    assert suggest_subject_id(Path("recording.mat")) == "recording"
    assert suggest_subject_id(Path("trailing_.mat")) == "trailing_"


def test_open_recording_dialog_fills_in_what_follows_from_the_file(qapp):
    dialog = OpenRecordingDialog(Settings(), recording=REFERENCE_FILE)
    assert dialog.subject_edit.text() == "v12_reference"
    assert dialog.results_edit.text() == str(REFERENCE_FILE.parent / "Results")
    names = [dialog.variable_box.itemText(k) for k in range(dialog.variable_box.count())]
    assert names == ["CM", "ref"]  # two variables: the person chooses
    assert not dialog.variable_box.isHidden()

    dialog.subject_edit.setText("bad/name")
    dialog.accept()
    assert "cannot contain" in dialog.note.text()
    assert dialog.result() == 0  # still open

    dialog.subject_edit.setText("Reference")
    dialog.eye_box.setCurrentText("right")
    dialog.accept()
    chosen = dialog.settings()
    assert (chosen.subject_id, chosen.eye, chosen.data_variable) == ("Reference", "right", "CM")
    assert chosen.data_file == REFERENCE_FILE
    assert chosen.results_root == REFERENCE_FILE.parent / "Results"


def test_open_recording_dialog_keeps_the_settings_in_use(qapp, tmp_path, reference_settings):
    base = dataclasses.replace(reference_settings, eye_monitor_distance_cm=70.0, eye="right")
    dialog = OpenRecordingDialog(base)
    assert dialog.subject_edit.text() == "Reference"  # the recording that is open
    assert dialog.eye_box.currentText() == "right"
    assert dialog.results_edit.text() == str(tmp_path / "Results")
    dialog.file_edit.setText("")
    dialog.accept()
    assert dialog.note.text() == "Choose the recording file."
    with pytest.raises(RuntimeError):
        dialog.settings()
    dialog.set_file(REFERENCE_FILE)
    dialog.variable_box.setCurrentText("CM")
    dialog.accept()
    assert dialog.settings().eye_monitor_distance_cm == 70.0
    assert dialog.settings().results_root == tmp_path / "Results"  # not moved by the file


def test_open_recording_from_the_window(empty_window, monkeypatch, reference_settings):
    def accept_at_once(dialog):
        dialog.subject_edit.setText("Chosen")
        dialog.variable_box.setCurrentText("CM")
        dialog.results_edit.setText(str(reference_settings.results_root))
        dialog.accept()
        return dialog.result()

    monkeypatch.setattr(OpenRecordingDialog, "exec", accept_at_once)
    assert empty_window.open_recording(REFERENCE_FILE)
    assert empty_window.session.recording.subject_id == "Chosen"

    monkeypatch.setattr(OpenRecordingDialog, "exec", lambda dialog: 0)  # Cancel
    assert not empty_window.open_recording()
    assert empty_window.session.recording.subject_id == "Chosen"


# ------------------------------------------------------------ starting the program
def test_the_command_line_opens_the_window(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(gui_app, "run", lambda *args: calls.append(args) or 0)
    monkeypatch.chdir(tmp_path)  # a folder without eyelabel.toml
    assert cli.main([]) == 0
    assert cli.main(["label", "rec.mat", "--settings", "my.toml"]) == 0
    (tmp_path / "eyelabel.toml").write_text('[subject]\nid = "A"\n', encoding="utf-8")
    assert cli.main(["label"]) == 0
    assert calls == [
        (None, None),
        (Path("my.toml"), Path("rec.mat")),
        (Path("eyelabel.toml"), None),
    ]


def test_run_shows_the_window_and_opens_what_was_asked(monkeypatch, tmp_path, qapp):
    file = tmp_path / "eyelabel.toml"
    lines = ["[subject]", 'id = "Reference"', 'data_variable = "CM"', ""]
    file.write_text("\n".join(lines), encoding="utf-8")
    seen = {"checks": 0}
    errors = []

    def look_and_close() -> None:
        """Wait until the recording is open, note what is shown, close the window."""
        seen["checks"] += 1
        windows = [w for w in qapp.topLevelWidgets() if isinstance(w, MainWindow) and w.isVisible()]
        ready = bool(windows) and windows[0].session is not None
        if not ready and seen["checks"] < 400:
            return
        watch.stop()
        if ready:
            seen["subject"] = windows[0].session.recording.subject_id
            seen["samples"] = windows[0].session.recording.n_samples
        QApplication.closeAllWindows()

    hook = sys.excepthook
    monkeypatch.setattr(sys, "excepthook", hook)  # whatever happens, put it back
    monkeypatch.setattr(gui_app.QMessageBox, "critical", lambda *args: errors.append(args))
    monkeypatch.setattr(MainWindow, "showMaximized", MainWindow.show)
    watch = QTimer()
    watch.setInterval(25)
    watch.timeout.connect(look_and_close)
    watch.start()
    assert gui_app.run(file, REFERENCE_FILE) == 0
    assert errors == []
    assert sys.excepthook is hook  # the error dialog goes away with the window
    assert own_windows(qapp) == []  # and so does the window itself
    assert (seen.get("subject"), seen.get("samples")) == ("Reference", 3270)


def test_an_unexpected_error_is_shown_not_swallowed(monkeypatch, empty_window):
    errors = []
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    monkeypatch.setattr(gui_app.QMessageBox, "critical", lambda *args: errors.append(args))
    gui_app._show_unexpected_errors(empty_window)
    try:
        raise ZeroDivisionError("a bug")
    except ZeroDivisionError as exc:
        sys.excepthook(type(exc), exc, exc.__traceback__)
    ((parent, title, message),) = errors
    assert parent is empty_window
    assert title == "Unexpected error"
    assert message.startswith("ZeroDivisionError: a bug")
    assert "nothing labelled so far is lost" in message
