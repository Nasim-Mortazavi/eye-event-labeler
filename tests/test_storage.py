"""Session files: writing, reading back, continuing from one."""

from __future__ import annotations

import dataclasses
import json
import math
import os
from datetime import datetime
from pathlib import Path

import pytest

from eyelabel import __version__
from eyelabel.errors import DataError, SessionError
from eyelabel.kinematics import compute_kinematics
from eyelabel.recording import build_recording
from eyelabel.session import ReviewStatus, Session
from eyelabel.storage import (
    FORMAT_VERSION,
    SessionStore,
    check_matches,
    list_session_files,
    read_session,
    restore_session,
    write_session,
)

from .conftest import FIXED_TIME, N_SAMPLES, make_synthetic_trials

LAUNCH = datetime(2026, 12, 2, 9, 0, 0)


def same_events(left, right) -> bool:
    """Equal, with a missing number equal to a missing number."""
    return len(left) == len(right) and all(
        all(
            a == b or (isinstance(a, float) and math.isnan(a) and math.isnan(b))
            for a, b in zip(dataclasses.astuple(x), dataclasses.astuple(y), strict=True)
        )
        for x, y in zip(left, right, strict=True)
    )


@pytest.fixture
def labelled(session: Session) -> Session:
    """Three labels (one over invalid data, one on the pupil plot), on window 3."""
    for kind, first, last, axis, window in (
        ("Saccade", 108, 138, 0, 0),
        ("Noise", 500, 515, 0, 2),
        ("Fixation", 600, 700, 2, 2),
    ):
        session.go_to(window)
        session.select(first, axis)
        session.select(last, axis)
        session.label(kind)
    return session


@pytest.fixture
def store(labelled: Session) -> SessionStore:
    return SessionStore.for_settings(labelled.settings, LAUNCH)


def fresh_session(session: Session, **changes) -> Session:
    """A new empty session on the same recording, optionally with other settings."""
    settings = dataclasses.replace(session.settings, **changes)
    recording = build_recording(make_synthetic_trials(), settings)
    return Session(recording, compute_kinematics(recording, settings), settings)


# -------------------------------------------------------------------- writing
def test_the_file_goes_to_the_subjects_folder(labelled, store, tmp_path):
    path = store.save(labelled, FIXED_TIME)
    folder = tmp_path / "Results" / "SelfTest" / "tmpResults"
    assert path == folder / "Session_2026-12-02_09-00-00.json"
    assert [item.name for item in folder.iterdir()] == [path.name]  # no temporary file left


def test_nothing_is_written_before_the_first_save(labelled, store):
    assert not store.directory.exists()
    assert store.earlier_files() == []
    assert store.latest_earlier() is None


def test_round_trip(labelled, store):
    labelled.set_reviewed(True)
    saved = read_session(store.save(labelled, FIXED_TIME))
    assert same_events(saved.events, labelled.events)
    assert saved.labels == tuple(event.label for event in labelled.events)
    assert saved.review_status is ReviewStatus.REVIEWED
    assert saved.saved_at == "2026-12-02T09:30:00"
    assert saved.app_version == __version__
    assert (saved.samples_per_window, saved.step, saved.window_count) == (240, 240, 6)
    assert saved.current_window == 3
    assert saved.start_sample == 480
    assert saved.settings["eye_monitor_distance_cm"] == 58.0

    info = saved.recording
    assert saved.subject_id == info.subject_id == "SelfTest"
    assert (info.eye, info.source, info.n_samples) == ("left", None, N_SAMPLES)
    assert info.sampling_rate == pytest.approx(120.0)
    assert info.valid_duration == pytest.approx(labelled.recording.valid_duration)
    assert info.duration == pytest.approx(labelled.recording.duration)
    assert info.used_trials == (1, 2, 3, 4)


def test_the_file_is_strict_json_with_null_for_missing_numbers(labelled, store):
    def refuse(name: str) -> float:
        raise AssertionError(f"{name} is not valid JSON")

    text = store.save(labelled).read_text(encoding="utf-8")
    document = json.loads(text, parse_constant=refuse)
    noise = document["events"][1]
    assert noise["type"] == "Noise"
    assert noise["amp_2d"] is None  # no valid gaze inside the selection
    assert noise["duration"] > 0
    assert document["format_version"] == FORMAT_VERSION
    assert "count samples from 0" in document["indexing"]
    assert math.isnan(read_session(store.path).events[1].amp_2d)


def test_saving_again_replaces_the_file(labelled, store):
    store.save(labelled)
    labelled.undo()
    store.save(labelled)
    assert len(read_session(store.path).events) == 2
    assert len(list_session_files(store.directory)) == 1


def test_an_empty_session_can_be_saved(session, tmp_path):
    saved = read_session(SessionStore(tmp_path / "s").save(session))
    assert saved.events == ()
    assert saved.review_status is ReviewStatus.NOT_STARTED


def test_a_failed_save_is_reported_not_raised_as_a_crash(labelled, tmp_path):
    blocker = tmp_path / "not_a_folder"
    blocker.write_text("x", encoding="utf-8")
    with pytest.raises(SessionError, match="AUTOSAVE FAILED"):
        SessionStore(blocker / "tmpResults").save(labelled)


def test_a_briefly_locked_file_is_tried_again(labelled, store, monkeypatch):
    real_replace = os.replace
    calls = []

    def flaky(source, target):
        calls.append(target)
        if len(calls) < 3:
            raise PermissionError("locked by the sync client")
        real_replace(source, target)

    monkeypatch.setattr("eyelabel.storage.os.replace", flaky)
    monkeypatch.setattr("eyelabel.storage.time.sleep", lambda seconds: None)
    store.save(labelled)
    assert len(calls) == 3
    assert len(read_session(store.path).events) == 3


def test_a_file_that_stays_locked_is_a_failed_save(labelled, store, monkeypatch):
    def locked(source, target):
        raise PermissionError("locked")

    monkeypatch.setattr("eyelabel.storage.os.replace", locked)
    monkeypatch.setattr("eyelabel.storage.time.sleep", lambda seconds: None)
    with pytest.raises(SessionError, match="AUTOSAVE FAILED"):
        store.save(labelled)


# ------------------------------------------------------------ files of a subject
def test_each_launch_has_its_own_file(labelled, store):
    store.save(labelled)
    same_second = SessionStore.for_settings(labelled.settings, LAUNCH)
    assert same_second.path.name == "Session_2026-12-02_09-00-00_2.json"
    later = SessionStore.for_settings(labelled.settings, datetime(2026, 12, 3, 8, 0, 0))
    same_second.save(labelled)
    later.save(labelled)

    names = [path.name for path in list_session_files(store.directory)]
    assert names == [
        "Session_2026-12-02_09-00-00.json",
        "Session_2026-12-02_09-00-00_2.json",
        "Session_2026-12-03_08-00-00.json",
    ]
    assert later.earlier_files() == [store.path, same_second.path]  # not its own file
    assert later.latest_earlier() == same_second.path
    assert store.latest_earlier() == later.path


def test_other_files_in_the_folder_are_ignored(labelled, store):
    store.save(labelled)
    (store.directory / "Data_2024-05-01_10-00-00.mat").write_bytes(b"old MATLAB autosave")
    (store.directory / "Session_2026-12-02_09-00-00.json.tmp").write_text("{", encoding="utf-8")
    assert list_session_files(store.directory) == [store.path]
    assert list_session_files(store.directory / "missing") == []


# ----------------------------------------------------------------- continuing
def test_continue_from_a_saved_session(labelled, store):
    labelled.set_reviewed(True)
    saved = read_session(store.save(labelled))
    session = fresh_session(labelled)
    outcome = restore_session(session, saved)
    assert outcome.message == "Loaded 3 label(s) from Session_2026-12-02_09-00-00.json."
    assert outcome.changed  # this launch's own file should get them too
    assert same_events(session.events, labelled.events)
    assert session.window == 2
    assert session.review_status is ReviewStatus.REVIEWED


def test_numbers_follow_the_current_settings_not_the_file(labelled, store):
    saved = read_session(store.save(labelled))
    session = fresh_session(labelled, degree_conversion="linear")
    restore_session(session, saved)
    stored, now = saved.events[0], session.events[0]
    assert now.label == stored.label
    assert now.amp_2d != pytest.approx(stored.amp_2d, rel=1e-3)
    assert now.duration == stored.duration


def test_a_changed_window_length_lands_on_the_same_place(labelled, store):
    saved = read_session(store.save(labelled))  # window 3 of 2 s starts at sample 480
    session = fresh_session(labelled, window_seconds=0.5)  # 60 samples per window
    restore_session(session, saved)
    assert session.window_bounds[0] == 480
    assert [event.window for event in session.events] == [2, 9, 11]  # worked out again


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"subject_id": "Other"}, "is subject SelfTest, this recording is Other"),
        ({"drop_last_trials": 2}, "has 1440 samples, this recording 1080"),
        ({"eye": "right"}, "labelled on the left eye, this is the right eye"),
    ],
)
def test_labels_of_another_recording_are_refused(labelled, store, changes, message):
    saved = read_session(store.save(labelled))
    session = fresh_session(labelled, **changes)
    with pytest.raises(DataError, match=message):
        check_matches(saved, session.recording)
    with pytest.raises(DataError, match="Not loaded"):
        restore_session(session, saved)
    assert session.events == ()


# -------------------------------------------------------------- damaged files
def rewrite(path: Path, change) -> None:
    document = json.loads(path.read_text(encoding="utf-8"))
    change(document)
    path.write_text(json.dumps(document), encoding="utf-8")


def test_unreadable_files_get_a_plain_message(tmp_path, labelled):
    with pytest.raises(SessionError, match="not found"):
        read_session(tmp_path / "Session_missing.json")
    path = tmp_path / "Session_x.json"
    path.write_text('{"format": "eyelabel-session", "events": [', encoding="utf-8")
    with pytest.raises(SessionError, match="cannot be read as a session file"):
        read_session(path)
    path.write_text('{"name": "something else"}', encoding="utf-8")
    with pytest.raises(SessionError, match="not an eyelabel session file"):
        read_session(path)
    path.write_text("[1, 2, 3]", encoding="utf-8")
    with pytest.raises(SessionError, match="not an eyelabel session file"):
        read_session(path)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda d: d.update(format_version=FORMAT_VERSION + 1), "newer version of eyelabel"),
        (lambda d: d.pop("format_version"), "no format version"),
        (lambda d: d.pop("events"), "damaged: 'events' is missing"),
        (lambda d: d["recording"].pop("n_samples"), "damaged: 'n_samples' is missing"),
        (lambda d: d["events"][0].pop("start_index"), "damaged: 'start_index' is missing"),
        (lambda d: d["events"][0].update(type=None), "damaged: 'type' of an event must be text"),
        (lambda d: d.update(review_status="Maybe"), "damaged: 'Maybe' is not a valid"),
        (lambda d: d["windows"].update(step="wide"), "damaged"),
    ],
)
def test_damaged_files_are_refused(labelled, store, change, message):
    path = store.save(labelled)
    rewrite(path, change)
    with pytest.raises(SessionError, match=message):
        read_session(path)


def test_fields_added_by_a_later_version_are_ignored(labelled, store):
    path = store.save(labelled)
    rewrite(path, lambda d: (d.update(note="hello"), d["events"][0].update(confidence=0.9)))
    assert len(read_session(path).events) == 3


def test_writing_directly_to_a_path(labelled, tmp_path):
    path = tmp_path / "deep" / "folder" / "export.json"
    write_session(path, labelled)
    assert read_session(path).subject_id == "SelfTest"
