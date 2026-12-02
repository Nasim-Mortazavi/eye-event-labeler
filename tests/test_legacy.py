"""Importing label files of the MATLAB GUI.

``v11_labels_example.mat`` and ``v12_session_example.mat`` were written by
MATLAB (``tools/make_legacy_fixtures.m``) on the made-up reference recording.
The V11 file has what the real ones have: the whole recording, GUI handles,
MATLAB string objects, and labels with the mistakes V11 allowed.
"""

from __future__ import annotations

import dataclasses
import hashlib
import math
from pathlib import Path

import numpy as np
import pytest
from scipy.io import savemat

from eyelabel import matfile
from eyelabel.errors import DataError
from eyelabel.legacy import import_legacy_labels, plan_import, read_legacy_file
from eyelabel.session import ReviewStatus, Session
from eyelabel.settings import DEFAULT_EVENT_TYPES
from eyelabel.storage import SessionStore, list_session_files, read_session

from .conftest import V11_LABELS_FILE, V12_SESSION_FILE

V11_SAMPLES = 2650  # V11 left out the last two trials, V12 and Python only the last

#: What the V11 example should become: type, click times, plot (0 = x, 1 = y).
EXPECTED_V11 = [
    ("Fixation", -0.50, 0.20, 0),  # first click left of the recording: sample 0
    ("Saccade", 0.58, 0.68, 0),  # saved twice in the file
    ("Noise", 1.20, 1.35, 0),  # inside a blink
    ("Saccade", 1.38, 1.47, 0),  # also in the Smooth list
    ("Saccade", 2.28, 2.36, 1),  # selected right to left
    ("Fixation", 3.40, 4.20, 1),
    ("OKN", 6.40, 6.60, 0),
    ("Smooth", 9.50, 10.30, 0),  # after the pause between trials
]


def nearest(t: np.ndarray, moment: float) -> int:
    """The sample V11 stored for a click: the nearest one of its recording."""
    return int(np.argmin(np.abs(t[:V11_SAMPLES] - moment)))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ------------------------------------------------------------------ V11 files
def test_a_v11_file_is_read_despite_handles_and_string_objects():
    legacy = read_legacy_file(V11_LABELS_FILE, DEFAULT_EVENT_TYPES)
    assert legacy.version == "V11"
    assert len(legacy.labels) == 11
    assert not legacy.in_label_order  # per-type lists: the order across types is lost
    assert legacy.time_axis.shape == (V11_SAMPLES,)
    assert legacy.subject_id is None
    assert legacy.other_lists == ()
    first = legacy.labels[0]
    assert (first.type, first.origin, first.axis) == ("Saccade", "Saccade #1", 1)
    assert first.samples == (146, 171)  # counted from 1, as MATLAB stored them
    assert first.times == (0.58, 0.68)


def test_v11_labels_are_checked_and_cleaned(reference_session):
    legacy = read_legacy_file(V11_LABELS_FILE, DEFAULT_EVENT_TYPES)
    report = plan_import(legacy, reference_session.recording)
    t = reference_session.recording.t

    assert report.found == 11
    assert report.duplicates == 1
    assert report.reordered == 1
    assert report.conflicts == ("1.380 to 1.468 s is both Saccade and Smooth: kept Saccade",)
    assert report.skipped == ("OKN #1 starts and ends on the same sample (5.000 s)",)

    expected = [
        (kind, nearest(t, first), nearest(t, last), axis)
        for kind, first, last, axis in EXPECTED_V11
    ]
    found = [(lb.type, lb.start_index, lb.end_index, lb.axis) for lb in report.labels]
    assert found == expected  # in time order
    assert all(lb.window is None and lb.labelled_at is None for lb in report.labels)
    assert report.start_sample == nearest(t, 9.50)  # continue where the labels end


def test_v11_import_makes_a_session_file(reference_session, reference_settings):
    before = sha256(V11_LABELS_FILE)
    store = SessionStore.for_settings(reference_settings)
    report = import_legacy_labels(V11_LABELS_FILE, reference_session, store)

    assert sha256(V11_LABELS_FILE) == before  # the old file is only read
    assert report.session_file == store.path
    assert list_session_files(store.directory) == [store.path]
    saved = read_session(store.path)
    assert [event.type for event in saved.events] == [kind for kind, *_ in EXPECTED_V11]
    assert saved.review_status is ReviewStatus.IN_PROGRESS
    assert saved.current_window == 5

    events = reference_session.events
    assert [event.window for event in events] == [1, 1, 1, 1, 2, 2, 4, 5]  # worked out here
    assert reference_session.window == 4
    saccade = events[1]
    assert saccade.duration == pytest.approx(0.1)
    assert 5 < saccade.amp_2d < 12  # degrees, from the data: V11 stored 0.43 (mouse height)
    assert saccade.max_speed > 150
    assert math.isnan(events[2].amp_2d)  # the label inside the blink has no numbers

    summary = report.summary()
    assert "8 of 11 label(s) imported from v11_labels_example.mat (V11 format)." in summary
    assert "Saccade 3, Fixation 2, Noise 1, OKN 1, Smooth 1" in summary
    assert "1 saved more than once: kept once" in summary
    assert "1 selected right to left: put in order" in summary
    assert "conflict: 1.380 to 1.468 s is both Saccade and Smooth" in summary
    assert "left out: OKN #1 starts and ends on the same sample" in summary
    assert str(store.path) in summary


def test_v11_labels_fit_the_recording_v11_itself_used(reference_settings):
    as_v11 = dataclasses.replace(reference_settings, drop_last_trials=2)
    session = Session.from_settings(as_v11)
    assert session.recording.n_samples == V11_SAMPLES
    report = import_legacy_labels(V11_LABELS_FILE, session, SessionStore.for_settings(as_v11))
    assert len(report.labels) == 8


def test_v11_labels_beyond_a_shorter_recording_are_left_out(reference_settings):
    shorter = dataclasses.replace(reference_settings, drop_last_trials=3)  # 2150 samples
    session = Session.from_settings(shorter)
    report = import_legacy_labels(V11_LABELS_FILE, session, SessionStore.for_settings(shorter))
    assert [label.type for label in report.labels] == [kind for kind, *_ in EXPECTED_V11[:-1]]
    (reason,) = [text for text in report.skipped if "outside" in text]
    assert reason.startswith("Smooth #1 is outside this recording (samples ")
    assert reason.endswith(" of 2150)")


def test_v11_labels_of_another_recording_are_refused(session, settings):
    store = SessionStore.for_settings(settings)
    with pytest.raises(DataError, match="labelled on another recording") as failure:
        import_legacy_labels(V11_LABELS_FILE, session, store)
    assert "from sample 2 on" in str(failure.value)
    assert session.events == ()
    assert not store.directory.exists()


# ------------------------------------------------------------------ V12 files
def test_a_v12_session_file_keeps_order_windows_and_times(reference_session, reference_settings):
    store = SessionStore.for_settings(reference_settings)
    report = import_legacy_labels(V12_SESSION_FILE, reference_session, store)
    t = reference_session.recording.t

    assert report.version == "V12"
    assert (report.found, report.duplicates, report.skipped) == (4, 0, ())
    events = reference_session.events
    assert [(e.type, e.axis, e.window) for e in events] == [
        ("Saccade", 0, 1),
        ("Fixation", 2, 2),  # on the pupil plot
        ("Saccade", 1, 4),  # relabelled from Smooth in V12: still one label
        ("Smooth", 0, 5),
    ]  # the order they were labelled in
    assert (events[0].start_index, events[0].end_index) == (nearest(t, 0.58), nearest(t, 0.68))
    assert all(len(e.labelled_at) == 19 and e.labelled_at[10] == "T" for e in events)
    assert reference_session.window == 4  # V12 was on window 5


def test_numbers_of_a_v12_session_are_the_ones_matlab_stored(reference_session, reference_settings):
    import_legacy_labels(
        V12_SESSION_FILE, reference_session, SessionStore.for_settings(reference_settings)
    )
    content = matfile.unwrap(matfile.load_variable(V12_SESSION_FILE, "tempData"))
    stored = matfile.structs(content.events)
    pairs = {
        "Duration": "duration",
        "Delta": "delta",
        "AmpX": "amp_x",
        "AmpY": "amp_y",
        "Amp2D": "amp_2d",
        "AveVelocity": "mean_velocity",
        "Max_vel": "max_speed",
        "Max_acc": "max_acceleration",
        "Max_vel_axis": "max_speed_axis",
        "Max_acc_axis": "max_acceleration_axis",
    }
    for matlab_event, event in zip(stored, reference_session.events, strict=True):
        for matlab_name, name in pairs.items():
            expected = float(getattr(matlab_event, matlab_name).ravel()[0])
            np.testing.assert_allclose(
                getattr(event, name), expected, rtol=1e-9, atol=1e-9, equal_nan=True
            )


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"subject_id": "Other"}, "is subject Reference, this recording is Other"),
        ({"drop_last_trials": 2}, "has 3270 samples, this recording 2650"),
    ],
)
def test_a_v12_file_of_another_recording_is_refused(reference_settings, changes, message):
    other = dataclasses.replace(reference_settings, **changes)
    session = Session.from_settings(other)
    with pytest.raises(DataError, match=message):
        import_legacy_labels(V12_SESSION_FILE, session, SessionStore.for_settings(other))
    assert session.events == ()


# ------------------------------------------- awkward files, written from Python
def cell(*items: dict) -> np.ndarray:
    """A MATLAB cell row."""
    out = np.empty((1, len(items)), dtype=object)
    for k, item in enumerate(items):
        out[0, k] = item
    return out


def old_label(samples, axis=1, times=None) -> dict:
    label = {
        "TimeInds": np.array(samples, dtype=float).reshape(-1, 1),
        "SelectedAxNum": float(axis),
        "Max_vel": np.zeros((0, 0)),
    }
    if times is not None:
        label["Time"] = np.array(times, dtype=float).reshape(-1, 1)
    return label


def write_old_file(path: Path, **lists: np.ndarray) -> Path:
    savemat(str(path), {"data": {"CurrInd": 2.0, **lists}})
    return path


def test_without_a_time_axis_each_label_is_checked_by_its_own_times(session, tmp_path, settings):
    t = session.recording.t
    path = write_old_file(
        tmp_path / "old.mat",
        saccadePoints=cell(
            old_label([109, 139], times=[0.9003, 1.1502]),  # clicks near samples 108 and 138
            old_label([101, 121], times=[3.0, 3.2]),  # labelled on some other recording
        ),
        fixationPoints=cell(old_label([301, 401], axis=2)),  # no times stored: taken as is
    )
    legacy = read_legacy_file(path, settings.event_types)
    assert legacy.time_axis is None
    report = plan_import(legacy, session.recording)
    assert [(lb.type, lb.start_index, lb.end_index, lb.axis) for lb in report.labels] == [
        ("Saccade", 108, 138, 0),
        ("Fixation", 300, 400, 1),
    ]
    assert report.skipped == (
        "Saccade #2 does not fit this recording: it was made at 3.000 to 3.200 s, "
        f"its samples are now at {t[100]:.3f} to {t[120]:.3f} s",
    )


def test_unusable_labels_are_left_out_with_the_reason(session, tmp_path, settings):
    path = write_old_file(
        tmp_path / "old.mat",
        saccadePoints=cell(
            old_label([]),
            old_label([10.5, 20]),
            old_label([10, 20], axis=7),
            old_label([1400, 1500]),
            old_label([0, 20]),  # MATLAB has no sample 0
            old_label([40, 60]),
        ),
        noisePoints=np.empty((0, 0), dtype=object),
        selectedPoints=cell(old_label([1, 2]), old_label([3, 4])),  # not a label list
        blinkPoints=cell(old_label([70, 80])),
    )
    legacy = read_legacy_file(path, settings.event_types)
    assert len(legacy.labels) == 6
    assert legacy.other_lists == ("blinkPoints",)
    report = plan_import(legacy, session.recording)
    assert [(lb.start_index, lb.end_index) for lb in report.labels] == [(39, 59)]
    assert report.skipped == (
        "Saccade #1 has no usable sample numbers",
        "Saccade #2 has no usable sample numbers",
        "Saccade #3 does not say which plot it was selected on",
        "Saccade #4 is outside this recording (samples 1400 to 1500 of 1440)",
        "Saccade #5 is outside this recording (samples 0 to 20 of 1440)",
    )
    assert "list blinkPoints matches no event type of the settings" in report.summary()


def test_a_file_with_nothing_usable_writes_no_session(session, tmp_path, settings):
    path = write_old_file(tmp_path / "old.mat", saccadePoints=cell(old_label([5, 5])))
    store = SessionStore.for_settings(settings)
    report = import_legacy_labels(path, session, store)
    assert report.labels == ()
    assert report.session_file is None
    assert not store.directory.exists()
    assert report.summary().startswith("0 of 1 label(s) imported from old.mat")


def test_files_that_are_not_label_files(tmp_path, settings):
    with pytest.raises(DataError, match="Label file not found"):
        read_legacy_file(tmp_path / "missing.mat", settings.event_types)
    other = tmp_path / "other.mat"
    savemat(str(other), {"results": np.arange(3.0)})
    with pytest.raises(DataError, match="no variable 'data' or 'tempData'"):
        read_legacy_file(other, settings.event_types)
    savemat(str(other), {"data": np.arange(3.0)})
    with pytest.raises(DataError, match="'data' is not a struct"):
        read_legacy_file(other, settings.event_types)
    other.write_bytes(b"not a MATLAB file at all")
    with pytest.raises(DataError, match="cannot be read"):
        read_legacy_file(other, settings.event_types)
