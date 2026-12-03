"""The reporting tables: one row per recording, one row per event."""

from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from eyelabel import __version__
from eyelabel.cli import main
from eyelabel.errors import ExportError
from eyelabel.export import (
    EVENT_COLUMNS,
    EVENTS_FILE,
    RECORDING_COLUMNS,
    RECORDINGS_FILE,
    build_tables,
    export_tables,
    latest_sessions,
    recording_id,
    table_text,
)
from eyelabel.kinematics import compute_kinematics
from eyelabel.recording import build_recording
from eyelabel.session import Session
from eyelabel.settings import Settings
from eyelabel.storage import SessionStore, read_session

from .conftest import FIXED_TIME, N_INVALID, N_SAMPLES, SAMPLING_RATE, make_synthetic_trials

LAUNCH = datetime(2026, 12, 2, 9, 0, 0)
LABELS = (  # type, first sample, last sample, plot, window (counted from 0)
    ("Saccade", 120, 126, 0, 0),  # the made-up saccade: 1.00 to 1.05 s
    ("Noise", 502, 512, 0, 2),  # over invalid data: nothing can be measured
    ("Fixation", 600, 700, 2, 2),  # on the pupil plot
)


def labelled_session(root: Path, subject: str, eye: str = "left", labels=LABELS) -> Session:
    """A session on the made-up recording, as if it were the recording of ``subject``."""
    settings = Settings(subject_id=subject, eye=eye, results_root=root)
    recording = build_recording(make_synthetic_trials(), settings)
    session = Session(
        recording, compute_kinematics(recording, settings), settings, clock=lambda: FIXED_TIME
    )
    for kind, first, last, axis, window in labels:
        session.go_to(window)
        session.select(first, axis)
        session.select(last, axis)
        session.label(kind)
    return session


def saved(session: Session, launch: datetime = LAUNCH, saved_at: datetime | None = None) -> Path:
    store = SessionStore.for_settings(session.settings, launch)
    return store.save(session, saved_at or launch + timedelta(minutes=5))


def read_table(path: Path) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8-sig"))))


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """A results folder with two recordings: three labels, and one label marked reviewed."""
    results = tmp_path / "Results"
    saved(labelled_session(results, "Sub01"))
    second = labelled_session(results, "Sub02", labels=LABELS[:1])
    second.set_reviewed(True)
    saved(second)
    return results


# --------------------------------------------------------------------- tables
def test_one_row_per_recording_and_one_per_event(root: Path):
    sessions, notes = latest_sessions(root)
    tables = build_tables(sessions)
    assert notes == []
    assert [row["recording_id"] for row in tables.recordings] == ["Sub01_left", "Sub02_left"]
    assert [row["recording_id"] for row in tables.events] == ["Sub01_left"] * 3 + ["Sub02_left"]
    assert [row["event_number"] for row in tables.events] == [1, 2, 3, 1]
    assert all(tuple(row) == RECORDING_COLUMNS for row in tables.recordings)
    assert all(tuple(row) == EVENT_COLUMNS for row in tables.events)


def test_the_recording_row_has_what_the_dashboard_needs(root: Path):
    sessions, _notes = latest_sessions(root)
    first, second = build_tables(sessions).recordings
    valid_seconds = (N_SAMPLES - N_INVALID) / SAMPLING_RATE
    assert first["subject_id"] == "Sub01"
    assert first["eye"] == "left"
    assert first["recording_file"] is None  # the made-up recording comes from no file
    assert first["sampling_rate_hz"] == pytest.approx(SAMPLING_RATE)
    assert first["trial_count"] == 4
    assert first["valid_duration_s"] == pytest.approx(valid_seconds)
    assert first["valid_duration_min"] == pytest.approx(valid_seconds / 60)
    assert first["duration_s"] > first["valid_duration_s"]
    assert (first["event_count"], first["review_status"]) == (3, "In progress")
    assert (second["event_count"], second["review_status"]) == (1, "Reviewed")
    assert first["session_file"] == "Session_2026-12-02_09-00-00.json"
    assert first["saved_at"] == "2026-12-02T09:05:00"
    assert first["app_version"] == __version__


def test_the_event_row_holds_the_measurements(root: Path):
    session = read_session(root / "Sub01" / "tmpResults" / "Session_2026-12-02_09-00-00.json")
    measured = session.events[0]
    saccade, noise, fixation = build_tables([session]).events[:3]
    assert (saccade["event_type"], saccade["plot"]) == ("Saccade", "x")
    assert saccade["start_time_s"] == pytest.approx(1.0)
    assert saccade["duration_ms"] == pytest.approx(50.0)
    assert saccade["amplitude_2d_deg"] == measured.amp_2d
    assert saccade["amplitude_on_plot"] == measured.delta == measured.amp_x
    assert saccade["peak_speed_2d_deg_s"] == measured.max_speed
    assert saccade["peak_acceleration_on_axis_deg_s2"] == measured.max_acceleration_axis
    assert (saccade["start_index"], saccade["end_index"], saccade["window"]) == (120, 126, 1)
    assert saccade["labelled_at"] == FIXED_TIME.isoformat(timespec="seconds")
    assert (noise["event_type"], noise["window"]) == ("Noise", 3)
    assert (fixation["event_type"], fixation["plot"]) == ("Fixation", "pupil")


def test_recording_id_is_subject_and_eye(root: Path):
    sessions, _notes = latest_sessions(root)
    assert [recording_id(item.recording) for item in sessions] == ["Sub01_left", "Sub02_left"]
    with pytest.raises(ExportError, match="More than one session for Sub01_left"):
        build_tables([sessions[0], sessions[0]])


# ----------------------------------------------------------------- the files
def test_export_writes_two_linked_csv_files(root: Path):
    report = export_tables(root)
    assert report.recordings_file == root / RECORDINGS_FILE
    assert report.events_file == root / EVENTS_FILE
    assert report.event_count == 4
    assert report.headline == f"Exported 2 recording(s) and 4 event(s) to {root}."

    recordings = read_table(report.recordings_file)
    events = read_table(report.events_file)
    assert tuple(recordings[0]) == RECORDING_COLUMNS
    assert tuple(events[0]) == EVENT_COLUMNS
    assert len(recordings) == 2
    assert len(events) == 4
    ids = [row["recording_id"] for row in recordings]
    assert len(set(ids)) == len(ids)  # a key: every recording once
    assert {row["recording_id"] for row in events} <= set(ids)  # every event has its recording
    for row in recordings:
        count = sum(event["recording_id"] == row["recording_id"] for event in events)
        assert int(row["event_count"]) == count
    assert not list(root.glob("*.tmp"))


def test_the_files_open_cleanly_in_excel_and_power_bi(root: Path):
    report = export_tables(root)
    raw = report.events_file.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")  # byte order mark: the encoding is recognised
    assert raw.count(b"\r\n") == 5  # header and four events
    events = read_table(report.events_file)
    saccade, noise = events[0], events[1]
    assert saccade["duration_ms"] == "50.0"  # a point as decimal sign, no rounding noise
    assert float(saccade["amplitude_2d_deg"]) > 0
    assert len(saccade["amplitude_2d_deg"].split(".")[1]) <= 6
    assert noise["amplitude_2d_deg"] == ""  # could not be measured: an empty cell
    assert noise["peak_speed_2d_deg_s"] == ""
    assert noise["duration_ms"] != ""
    recording = read_table(report.recordings_file)[0]
    assert recording["sampling_rate_hz"] == "120.0"
    assert recording["recording_file"] == ""


def test_text_with_commas_and_quotes_stays_in_its_cell():
    text = table_text([{"a": 'OKN, "fast"', "b": 2, "c": None}], ("a", "b", "c"))
    assert list(csv.reader(io.StringIO(text))) == [["a", "b", "c"], ['OKN, "fast"', "2", ""]]


def test_export_into_another_folder(root: Path, tmp_path: Path):
    report = export_tables(root, tmp_path / "dashboard")
    assert report.recordings_file == tmp_path / "dashboard" / RECORDINGS_FILE
    assert report.events_file.exists()
    assert not (root / EVENTS_FILE).exists()
    assert str(tmp_path / "dashboard") in report.headline


def test_a_table_that_cannot_be_written_is_reported(root: Path, monkeypatch):
    def refuse(path, text, encoding="utf-8"):
        raise PermissionError("in use by another process")

    monkeypatch.setattr("eyelabel.export.write_text_safely", refuse)
    with pytest.raises(ExportError, match=r"recordings\.csv could not be written") as failure:
        export_tables(root)
    assert "close it there and export again" in str(failure.value)


# --------------------------------------------------- which session file counts
def test_the_newest_session_of_a_recording_counts(root: Path):
    later = labelled_session(root, "Sub01", labels=LABELS[:2])
    saved(later, launch=LAUNCH + timedelta(hours=3))
    sessions, notes = latest_sessions(root)
    assert notes == []
    assert [len(item.events) for item in sessions] == [2, 1]
    assert sessions[0].path.name == "Session_2026-12-02_12-00-00.json"


def test_the_two_eyes_of_a_subject_are_two_recordings(root: Path):
    saved(labelled_session(root, "Sub01", eye="right", labels=LABELS[:1]), LAUNCH + timedelta(1))
    report = export_tables(root)
    rows = read_table(report.recordings_file)
    assert [row["recording_id"] for row in rows] == ["Sub01_left", "Sub01_right", "Sub02_left"]
    assert [row["event_count"] for row in rows] == ["3", "1", "1"]
    assert [row["eye"] for row in rows] == ["left", "right", "left"]


def test_a_damaged_file_is_left_out_and_the_one_before_it_counts(root: Path):
    folder = root / "Sub01" / "tmpResults"
    (folder / "Session_2026-12-03_08-00-00.json").write_text("{ not json", encoding="utf-8")
    (root / "notes").mkdir()  # a folder without sessions is no recording
    (root / "readme.txt").write_text("not a folder", encoding="utf-8")
    report = export_tables(root)
    assert [recording_id(item.recording) for item in report.sessions] == [
        "Sub01_left",
        "Sub02_left",
    ]
    assert report.sessions[0].path.name == "Session_2026-12-02_09-00-00.json"
    (note,) = report.notes
    assert note.startswith("Sub01: Session_2026-12-03_08-00-00.json cannot be read")
    assert "Left out:" in report.summary()
    assert note in report.summary()


def test_a_recording_copied_to_a_second_folder_is_counted_once(root: Path):
    copy = root / "Sub01 (copy)" / "tmpResults"
    copy.mkdir(parents=True)
    newer = labelled_session(root, "Sub01", labels=LABELS[:1])
    store = SessionStore(copy, LAUNCH)
    store.save(newer, LAUNCH + timedelta(days=1))
    sessions, notes = latest_sessions(root)
    assert [recording_id(item.recording) for item in sessions] == ["Sub01_left", "Sub02_left"]
    assert sessions[0].path.parent == copy  # the one saved last
    assert notes == [
        "Sub01_left has sessions in two folders; the older one is left out "
        "(Sub01/Session_2026-12-02_09-00-00.json)."
    ]


def test_nothing_to_export(tmp_path: Path):
    for folder in (tmp_path / "missing", tmp_path):
        report = export_tables(folder)
        assert report.sessions == ()
        assert report.recordings_file is None
        assert report.summary() == f"Nothing to export: no saved sessions in {folder}."
    assert not list(tmp_path.glob("*.csv"))


def test_the_summary_lists_the_session_file_of_every_recording(root: Path):
    report = export_tables(root)
    lines = report.summary().splitlines()
    assert lines[0] == report.headline
    assert lines[-2].split() == [
        "Sub01_left",
        "3",
        "event(s)",
        "In",
        "progress",
        "Session_2026-12-02_09-00-00.json",
    ]
    assert lines[-1].split()[:4] == ["Sub02_left", "1", "event(s)", "Reviewed"]
    assert report.summary(limit=1).splitlines()[-1] == "  ... and 1 more"


# ---------------------------------------------------------------- command line
def test_export_command(root: Path, tmp_path: Path, capsys):
    settings_file = tmp_path / "eyelabel.toml"
    settings_file.write_text(
        f'[subject]\nid = "Sub01"\n[results]\nroot = "{root.as_posix()}"\n', encoding="utf-8"
    )
    assert main(["export", "--settings", str(settings_file)]) == 0
    out = capsys.readouterr().out
    assert "Exported 2 recording(s) and 4 event(s)" in out
    assert (root / EVENTS_FILE).exists()

    assert main(["export", "--settings", str(settings_file), "--out", str(tmp_path / "bi")]) == 0
    assert (tmp_path / "bi" / RECORDINGS_FILE).exists()


def test_export_command_without_sessions(tmp_path: Path, capsys):
    settings_file = tmp_path / "eyelabel.toml"
    settings_file.write_text('[subject]\nid = "Sub01"\n', encoding="utf-8")
    assert main(["export", "--settings", str(settings_file)]) == 1
    assert "Nothing to export" in capsys.readouterr().out
