"""The analysis plots and the export of the tables, driven without a screen."""

from __future__ import annotations

import csv
import io
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import QTimer
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from eyelabel import cli
from eyelabel.export import EVENTS_FILE, RECORDINGS_FILE
from eyelabel.gui import app as gui_app
from eyelabel.gui import text
from eyelabel.gui.charts import ChartWindow, EventPlotWindow, MainSequenceWindow
from eyelabel.storage import read_session

from .conftest import REFERENCE_FILE
from .gui_support import LEFT, Window, own_windows, select

pytestmark = pytest.mark.usefixtures("tidy_windows")


def label_fast_stretches(window: Window, kind: str = "Saccade") -> int:
    """Label every stretch of the recording faster than 60 deg/s. Returns how many."""
    session = window.session
    fast = np.nan_to_num(session.kinematics.speed) > 60
    edges = np.flatnonzero(np.diff(fast.astype(int)))
    labelled = 0
    for start, stop in zip(edges[::2], edges[1::2], strict=False):
        if stop - start >= 3:
            session.select(int(start) - 2, 0)
            session.select(int(stop) + 3, 0)
            window.label(kind)
            labelled += 1
    return labelled


def curve_points(curve) -> tuple[np.ndarray, np.ndarray]:
    """What a curve shows; two empty arrays when it shows nothing."""
    x, y = curve.getData()
    if x is None:
        return np.empty(0), np.empty(0)
    return np.asarray(x), np.asarray(y)


def open_charts(qapp) -> list:
    """The analysis windows on screen."""
    return [w for w in qapp.topLevelWidgets() if isinstance(w, ChartWindow) and w.isVisible()]


def legend_names(chart: MainSequenceWindow) -> list[str]:
    return [label.text for _sample, label in chart.legend.items]


# ----------------------------------------------------------- one event, close up
def test_plot_without_a_selection_or_label_says_so(window):
    QTest.mouseClick(window.side.plot_button, LEFT)
    assert window.message_label.text() == "Nothing to plot: select or label an event first."
    assert window.event_plot is None


def test_plot_shows_the_selection_close_up(window, qapp):
    select(window, 0.58, 0.68)
    QTest.mouseClick(window.side.plot_button, LEFT)
    qapp.processEvents()
    chart = window.event_plot
    assert isinstance(chart, EventPlotWindow)
    assert chart.isVisible()
    assert chart.windowTitle() == "Selected event"

    preview = window.session.preview()
    assert chart.plot.titleLabel.text == text.close_up_title(preview)
    assert chart.plot.titleLabel.text.startswith("Selection: 100 ms, ")
    t, position = curve_points(chart.position_curve)
    assert t.size == preview.end_index - preview.start_index + 1
    assert (t[0], t[-1]) == (preview.start_time, preview.end_time)
    kin = window.session.kinematics
    np.testing.assert_array_equal(position, kin.x_deg[preview.start_index : preview.end_index + 1])
    _t, speed = curve_points(chart.speed_curve)
    assert speed.max() == pytest.approx(preview.max_speed)
    peak_time, peak_speed = (values[0] for values in chart.peak_marker.getData())
    assert peak_speed == pytest.approx(preview.max_speed)
    assert preview.start_time < peak_time < preview.end_time
    assert chart.mid_line.value() == pytest.approx((preview.start_time + preview.end_time) / 2)
    assert chart.plot.getAxis("left").labelText == "Horizontal position (deg)"
    assert chart.plot.getAxis("right").labelText == "2D speed (deg/s)"
    assert chart.plot.getAxis("bottom").labelText == "Time (s)"


def test_the_open_plot_follows_the_selection_and_the_labels(window, qapp):
    select(window, 0.58, 0.68)
    window.plot_event_action.trigger()
    chart = window.event_plot
    window.label("Saccade")
    assert chart.plot.titleLabel.text.startswith("Saccade: 100 ms, ")  # now the last label

    select(window, 0.80, 1.10, axis=2)  # a selection on the pupil plot
    assert chart.plot.titleLabel.text.startswith("Selection: 300 ms, ")
    assert chart.plot.getAxis("left").labelText == "Pupil size"
    t, _pupil = curve_points(chart.position_curve)
    assert t[0] == pytest.approx(0.80)

    window.cancel_selection()  # nothing selected: back to the last label
    assert chart.plot.titleLabel.text.startswith("Saccade: 100 ms, ")
    window.next_window()  # going to another window changes nothing
    assert chart.close_up.event == window.session.events[-1]

    chart.close()
    select(window, 2.5, 2.6)  # a closed plot is left alone
    assert chart.close_up.event == window.session.events[-1]
    window.plot_event()  # and opens again on request, in the same window
    assert window.event_plot is chart
    assert chart.isVisible()
    assert chart.plot.titleLabel.text.startswith("Selection: ")


def test_plot_of_an_event_without_valid_data(window, qapp):
    session = window.session
    invalid = np.flatnonzero(np.isnan(session.kinematics.x_deg))
    runs = np.split(invalid, np.flatnonzero(np.diff(invalid) > 1) + 1)
    run = max(runs, key=len)
    session.select(int(run[0]), 0)
    session.select(int(run[-1]), 0)
    window.label("Noise")
    window.plot_event()
    chart = window.event_plot
    assert chart.plot.titleLabel.text.startswith("Noise: ")
    assert text.MISSING in chart.plot.titleLabel.text
    assert curve_points(chart.speed_curve)[0].size == 0
    assert chart.peak_marker.getData()[0].size == 0


# -------------------------------------------------- peak speed against amplitude
def test_peak_speed_against_amplitude(window, qapp):
    count = label_fast_stretches(window)
    assert count == 11
    window.main_sequence_action.trigger()
    qapp.processEvents()
    chart = window.main_sequence
    assert isinstance(chart, MainSequenceWindow)
    assert chart.isVisible()
    assert chart.event_type == "Saccade"  # the first type of the settings
    types = [chart.type_box.itemText(k) for k in range(chart.type_box.count())]
    assert types == list(window.settings.event_types)

    sequence = chart.sequence
    assert sequence.count == 11
    used = ~sequence.is_outlier
    x, y = chart.points.getData()
    np.testing.assert_array_equal(x, sequence.amplitude[used])
    np.testing.assert_array_equal(y, sequence.peak_speed[used])
    assert chart.left_out.getData()[0].size == sequence.outlier_count == 2
    line_x, line_y = curve_points(chart.fit_line)
    slope, intercept = sequence.fit
    assert (line_x[0], line_x[-1]) == (sequence.amplitude.min(), sequence.amplitude.max())
    np.testing.assert_allclose(line_y, slope * line_x + intercept)
    assert 20 < slope < 60  # faster for larger saccades

    assert legend_names(chart) == [
        text.fit_caption(sequence),
        "Saccade (n = 9)",
        "Left out of fit (n = 2)",
    ]
    assert chart.plot.titleLabel.text == "Saccade: peak speed vs. amplitude"
    assert chart.plot.getAxis("bottom").labelText == "Amplitude (deg)"
    assert chart.plot.getAxis("left").labelText == "Peak speed (deg/s)"
    assert chart.note.text() == "11 Saccade events  \N{MIDDLE DOT}  2 left out of the fit"


def test_the_plot_follows_the_chosen_type_and_the_labels(window, qapp):
    label_fast_stretches(window)
    window.show_main_sequence()
    chart = window.main_sequence

    chart.type_box.setCurrentText("Fixation")
    assert chart.note.text() == "No Fixation events to plot"
    assert chart.points.getData()[0].size == 0
    assert curve_points(chart.fit_line)[0].size == 0
    assert not chart.legend.isVisible()

    window.go_to(1)
    select(window, 0.80, 1.10, axis=1)
    window.label("Fixation")  # the open plot keeps its type and shows the new label
    assert chart.event_type == "Fixation"
    assert chart.sequence.count == 1
    assert legend_names(chart) == ["Fixation (n = 1)"]
    assert chart.note.text().startswith("1 Fixation event  \N{MIDDLE DOT}  no line")

    window.undo()
    assert chart.sequence.count == 0
    chart.type_box.setCurrentText("Saccade")
    assert chart.sequence.count == 11


def test_a_type_that_left_the_settings_can_still_be_plotted(window):
    select(window, 0.58, 0.68)
    window.label("Saccade")
    select(window, 1.38, 1.47)
    window.label("Saccade")
    chart = MainSequenceWindow()
    chart.set_events(window.session.events, ("Fixation", "Smooth"), "Saccade")
    types = [chart.type_box.itemText(k) for k in range(chart.type_box.count())]
    assert types == ["Fixation", "Smooth", "Saccade"]
    assert chart.event_type == "Saccade"
    assert chart.sequence.count == 2
    assert chart.note.text().startswith("2 Saccade events  \N{MIDDLE DOT}  no line")


def test_saving_a_plot_as_a_picture(window, tmp_path, qapp):
    label_fast_stretches(window)
    window.show_main_sequence()
    chart = window.main_sequence
    qapp.processEvents()

    saved = chart.save_picture(tmp_path / "speed")  # the ending is added
    assert saved == tmp_path / "speed.png"
    picture = QImage(str(saved))
    assert picture.width() == 2 * chart.chart.viewport().width()  # twice the screen, for print
    assert picture.height() == 2 * chart.chart.viewport().height()
    colours = {picture.pixelColor(x, picture.height() // 2).name() for x in range(picture.width())}
    assert len(colours) > 2  # something is drawn on it
    assert chart.note.text() == "Saved speed.png."

    chart._pick_save_file = lambda suggested: None  # Cancel in the file dialog
    assert chart.save_picture() is None
    asked = []
    chart._pick_save_file = lambda suggested: asked.append(suggested) or tmp_path / "b.png"
    QTest.mouseClick(chart.save_button, LEFT)
    assert asked == ["Saccade_peak_speed_vs_amplitude.png"]
    assert (tmp_path / "b.png").exists()

    assert chart.save_picture(tmp_path / "no such folder" / "c.png") is None
    assert chart.note.text() == "Picture not saved: c.png could not be written."

    select(window, 0.58, 0.68)
    window.plot_event()
    assert window.event_plot.picture_name() == "Selection_0.580s.png"


def test_the_plots_go_with_their_recording(window, reference_settings, qapp):
    select(window, 0.58, 0.68)
    window.label("Saccade")
    window.plot_event()
    window.show_main_sequence()
    first = (window.event_plot, window.main_sequence)
    assert all(chart.isVisible() for chart in first)
    QTest.mouseClick(window.event_plot.close_button, LEFT)
    assert not first[0].isVisible()
    window.plot_event()

    assert window.open_session(reference_settings)  # another recording: the plots close
    assert (window.event_plot, window.main_sequence) == (None, None)
    assert open_charts(qapp) == []

    window.show_main_sequence()
    assert window.main_sequence.sequence.count == 0
    assert open_charts(qapp) == [window.main_sequence]
    window.close()  # the plots close with the window
    qapp.processEvents()
    assert window.main_sequence is None
    assert open_charts(qapp) == []


def test_the_analysis_menu_and_its_keys(window):
    assert window.plot_event_action.shortcut().toString() == "Ctrl+P"
    assert window.main_sequence_action.shortcut().toString() == "Ctrl+M"
    assert window.export_action.shortcut().toString() == "Ctrl+E"
    menus = {action.text(): action.menu() for action in window.menuBar().actions()}
    assert list(menus) == ["&File", "&Edit", "&Label", "&Go", "&Analysis", "&Help"]
    assert menus["&Analysis"].actions() == [window.plot_event_action, window.main_sequence_action]
    assert window.export_action in menus["&File"].actions()
    for key in ("Ctrl+P", "Ctrl+M", "Ctrl+E"):
        assert key in text.HOW_TO_LABEL


def test_nothing_happens_without_a_recording(empty_window):
    for action in (
        empty_window.plot_event_action,
        empty_window.main_sequence_action,
        empty_window.export_action,
    ):
        assert not action.isEnabled()
    empty_window.plot_event()
    empty_window.show_main_sequence()
    empty_window.export_tables()
    assert (empty_window.event_plot, empty_window.main_sequence) == (None, None)
    assert empty_window.shown == []


# ---------------------------------------------------------------------- export
def read_table(path: Path) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8-sig"))))


def test_export_writes_the_tables_of_the_results_folder(window, qapp):
    select(window, 0.58, 0.68)
    window.label("Saccade")
    select(window, 0.80, 1.10, axis=1)
    window.label("Fixation")
    window.set_reviewed(True)
    root = window.settings.results_root

    QTest.mouseClick(window.side.export_button, LEFT)

    assert window.message_label.text() == f"Exported 1 recording(s) and 2 event(s) to {root}."
    ((kind, title, message),) = window.shown
    assert (kind, title) == ("information", "Export tables")
    assert message.startswith("<pre>Exported 1 recording(s) and 2 event(s)")
    assert window.store.path.name in message
    (recording,) = read_table(root / RECORDINGS_FILE)
    assert recording["recording_id"] == "Reference_left"
    assert recording["recording_file"] == REFERENCE_FILE.name
    assert (recording["event_count"], recording["review_status"]) == ("2", "Reviewed")
    assert recording["session_file"] == window.store.path.name
    events = read_table(root / EVENTS_FILE)
    assert [row["event_type"] for row in events] == ["Saccade", "Fixation"]
    assert [row["plot"] for row in events] == ["x", "y"]
    assert float(events[0]["amplitude_2d_deg"]) == pytest.approx(
        window.session.events[0].amp_2d, abs=1e-6
    )


def test_export_includes_what_was_labelled_a_moment_ago(window):
    select(window, 0.58, 0.68)
    window.label("Saccade")
    window.export_tables()
    window.next_window()  # the window on screen is saved with the session
    select(window, 2.5, 2.6)
    window.label("Noise")
    window.export_action.trigger()
    events = read_table(window.settings.results_root / EVENTS_FILE)
    assert [row["event_type"] for row in events] == ["Saccade", "Noise"]
    assert read_session(window.store.path).current_window == 2


def test_export_before_anything_is_labelled(window):
    window.export_tables()
    assert window.message_label.text().startswith("Nothing to export: no saved sessions in ")
    assert not (window.settings.results_root / EVENTS_FILE).exists()
    assert not window.store.path.exists()  # and no empty session file is left behind


def test_a_failed_export_is_shown(window, monkeypatch):
    select(window, 0.58, 0.68)
    window.label("Saccade")

    def refuse(path, text, encoding="utf-8"):
        raise PermissionError("in use by another process")

    monkeypatch.setattr("eyelabel.export.write_text_safely", refuse)
    window.export_tables()
    assert window.message_label.text() == "Nothing exported."
    kind, title, message = window.shown[-1]
    assert (kind, title) == ("warning", "Tables not exported")
    assert "recordings.csv could not be written" in message
    assert QApplication.overrideCursor() is None  # the wait cursor is gone again


def test_export_stops_when_the_labels_cannot_be_saved(window, monkeypatch):
    select(window, 0.58, 0.68)
    window.label("Saccade")

    def refuse(source, target):
        raise PermissionError("the disk is locked")

    monkeypatch.setattr("eyelabel.storage.os.replace", refuse)
    monkeypatch.setattr("eyelabel.storage.time.sleep", lambda seconds: None)
    window.export_tables()
    kind, title, message = window.shown[-1]
    assert (kind, title) == ("warning", "Tables not exported")
    assert message.startswith("AUTOSAVE FAILED")
    assert window.saved_label.text() == "NOT SAVED"
    assert not (window.settings.results_root / EVENTS_FILE).exists()


# ---------------------------------------------------------------- command line
def settings_file_for(reference_settings, folder: Path) -> Path:
    file = folder / "eyelabel.toml"
    lines = [
        "[subject]",
        'id = "Reference"',
        f'data_file = "{REFERENCE_FILE.as_posix()}"',
        'data_variable = "CM"',
        "[results]",
        f'root = "{reference_settings.results_root.as_posix()}"',
        "",
    ]
    file.write_text("\n".join(lines), encoding="utf-8")
    return file


def test_the_plot_command_shows_a_saved_session(
    window, reference_settings, tmp_path, monkeypatch, capsys
):
    file = settings_file_for(reference_settings, tmp_path)
    calls = []
    monkeypatch.setattr(gui_app, "run_main_sequence", lambda *args: calls.append(args) or 0)

    assert cli.main(["plot", "--settings", str(file)]) == 2  # nothing saved yet
    assert "No saved sessions for Reference" in capsys.readouterr().err

    select(window, 0.58, 0.68)
    window.label("Saccade")
    assert cli.main(["plot", "--settings", str(file)]) == 0
    assert cli.main(["plot", "--settings", str(file), "--type", "Smooth"]) == 0
    session_file = str(window.store.path)
    assert cli.main(["plot", "--settings", str(file), "--session", session_file]) == 0
    assert [(len(saved.events), kind) for saved, _types, kind in calls] == [
        (1, "Saccade"),
        (1, "Smooth"),
        (1, "Saccade"),
    ]
    assert calls[0][1] == reference_settings.event_types

    assert cli.main(["plot", "--settings", str(file), "--type", "Blink"]) == 2
    assert 'No event type "Blink". Choose one of: Saccade, Smooth' in capsys.readouterr().err
    assert len(calls) == 3


def test_run_main_sequence_shows_the_plot_until_it_is_closed(window, qapp):
    label_fast_stretches(window)
    saved = read_session(window.store.path)
    types = window.settings.event_types
    window.close()  # the plot is the only window, as when started from the command line
    qapp.processEvents()
    seen = {}

    def look_and_close() -> None:
        (chart,) = [w for w in own_windows(qapp) if isinstance(w, MainSequenceWindow)]
        seen["title"] = chart.windowTitle()
        seen["type"] = chart.event_type
        seen["count"] = chart.sequence.count
        chart.close()

    QTimer.singleShot(200, look_and_close)
    assert gui_app.run_main_sequence(saved, types, "Saccade") == 0
    assert seen == {
        "title": "Reference, left eye: peak speed vs amplitude",
        "type": "Saccade",
        "count": 11,
    }
    assert [w for w in own_windows(qapp) if isinstance(w, MainSequenceWindow)] == []
