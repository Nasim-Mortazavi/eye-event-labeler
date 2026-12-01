from __future__ import annotations

import dataclasses
import logging
from pathlib import Path

import numpy as np
import pytest
from scipy.io import savemat

from eyelabel.errors import DataError
from eyelabel.recording import build_recording, load_recording, read_gaze_trials
from eyelabel.settings import Settings

from .conftest import (
    N_INVALID,
    N_SAMPLES,
    REFERENCE_FILE,
    SAMPLES_PER_TRIAL,
    SAMPLING_RATE,
    make_synthetic_trials,
)


def write_mat(path: Path, trials: list[np.ndarray], name: str = "Rec") -> None:
    """A .mat with a struct array like the real files: trial.UserVars.Tobii_Gaze."""
    array = np.empty((1, len(trials)), dtype=[("UserVars", "O")])
    for k, gaze in enumerate(trials):
        array["UserVars"][0, k] = {"Tobii_Gaze": gaze}
    savemat(str(path), {name: array})


def test_last_trial_is_dropped(recording):
    assert recording.n_samples == N_SAMPLES
    assert recording.used_trials == (1, 2, 3, 4)
    assert recording.trial_id[0] == 1
    assert recording.trial_id[-1] == 4


def test_invalid_samples_become_nan(recording):
    assert np.count_nonzero(np.isnan(recording.x)) == N_INVALID
    assert np.count_nonzero(np.isnan(recording.y)) == N_INVALID
    assert np.count_nonzero(np.isnan(recording.pupil)) == N_INVALID


def test_time_and_rate(recording):
    assert recording.t[0] == 0
    assert recording.sampling_rate == pytest.approx(SAMPLING_RATE, abs=1e-6)
    assert recording.duration == pytest.approx((N_SAMPLES - 1) / SAMPLING_RATE + 0.5)
    assert recording.valid_duration == pytest.approx((N_SAMPLES - N_INVALID) / SAMPLING_RATE)
    assert recording.invalid_fraction == pytest.approx(N_INVALID / N_SAMPLES)


def test_trial_without_gaze_is_skipped(trials, settings):
    trials[1] = None
    trials[2] = np.empty((9, 0))
    rec = build_recording(trials, settings)
    assert rec.n_samples == 2 * SAMPLES_PER_TRIAL
    assert rec.used_trials == (1, 4)


def test_right_eye_rows(trials, settings):
    rec = build_recording(trials, dataclasses.replace(settings, eye="right"))
    assert rec.x[0] == pytest.approx(0.41)
    assert rec.eye == "right"


def test_input_arrays_are_not_modified(trials, settings):
    before = [trial.copy() for trial in trials]
    build_recording(trials, settings)
    for kept, original in zip(trials, before, strict=True):
        np.testing.assert_array_equal(kept, original)


def test_dropping_every_trial_is_an_error(trials, settings):
    with pytest.raises(DataError, match="No trials left"):
        build_recording(trials, dataclasses.replace(settings, drop_last_trials=5))


def test_no_gaze_at_all_is_an_error(settings):
    with pytest.raises(DataError, match="No Tobii_Gaze"):
        build_recording([None, None, None], settings)


# ------------------------------------------------------------------ .mat files
def test_round_trip_through_a_mat_file(tmp_path, settings):
    path = tmp_path / "rec.mat"
    write_mat(path, make_synthetic_trials())
    rec = load_recording(dataclasses.replace(settings, data_file=path))
    direct = build_recording(make_synthetic_trials(), settings)
    np.testing.assert_array_equal(rec.x, direct.x)
    np.testing.assert_array_equal(rec.t, direct.t)
    assert rec.source == path


def test_matlab_written_file_is_read():
    trials = read_gaze_trials(REFERENCE_FILE, "CM")
    assert len(trials) == 6
    assert all(trial.shape[0] == 14 for trial in trials)


def test_single_variable_is_used_with_a_warning(tmp_path, caplog):
    path = tmp_path / "rec.mat"
    write_mat(path, make_synthetic_trials(), name="CircleMaze_Sub02")
    with caplog.at_level(logging.WARNING):
        trials = read_gaze_trials(path, "CircleMaze_Sub01_02")
    assert len(trials) == 5
    assert "CircleMaze_Sub02" in caplog.text
    assert "CircleMaze_Sub01_02" in caplog.text


def test_single_variable_without_a_name_is_silent(tmp_path, caplog):
    path = tmp_path / "rec.mat"
    write_mat(path, make_synthetic_trials())
    with caplog.at_level(logging.WARNING):
        read_gaze_trials(path)
    assert caplog.text == ""


def test_several_variables_need_a_name():
    with pytest.raises(DataError, match="several variables"):
        read_gaze_trials(REFERENCE_FILE)
    with pytest.raises(DataError, match='"Nope" is not in'):
        read_gaze_trials(REFERENCE_FILE, "Nope")


def test_missing_and_broken_files(tmp_path, settings):
    with pytest.raises(DataError, match="not found"):
        read_gaze_trials(tmp_path / "nothing.mat")
    for content in (b"", b"this is not a MATLAB file", b"x" * 500):
        broken = tmp_path / "broken.mat"
        broken.write_bytes(content)
        with pytest.raises(DataError, match="cannot be read"):
            read_gaze_trials(broken)
    with pytest.raises(DataError, match="No recording file"):
        load_recording(Settings())


def test_v73_file_gets_a_how_to_fix_message(tmp_path):
    # the header of a file saved with -v7.3: version 2.0, little-endian
    header = b"MATLAB 7.3 MAT-file".ljust(124, b" ") + bytes([0, 2]) + b"IM"
    path = tmp_path / "new_format.mat"
    path.write_bytes(header + b"\x00" * 64)
    with pytest.raises(DataError, match=r"v7\.3 format"):
        read_gaze_trials(path)
