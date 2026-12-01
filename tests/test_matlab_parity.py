"""The Python engine must give the same numbers as MATLAB V12.

``tests/data/matlab_v12_reference.mat`` was written by MATLAB R2023b running the
V12 code (``tools/make_matlab_reference.m``) on a made-up recording built to be
awkward: noise, 13 saccades, a pause between trials, a dropped frame, invalid
stretches that leave runs of 1, 3, 10, 11 and 12 samples, and samples that are
invalid in y only or in the pupil only. The file holds the input trials (``CM``)
and V12's results (``ref``). Here the same input goes through the Python code
and every result is compared.
"""

from __future__ import annotations

import dataclasses

import numpy as np
import pytest
from scipy.io import loadmat

from eyelabel.events import measure_event
from eyelabel.kinematics import compute_kinematics
from eyelabel.recording import build_recording, read_gaze_trials
from eyelabel.settings import Settings
from eyelabel.windowing import WindowLayout

from .conftest import REFERENCE_FILE

BASE = Settings(subject_id="Reference")
VARIANTS = {
    "atan_left": BASE,
    "linear_left": dataclasses.replace(BASE, degree_conversion="linear"),
    "atan_right": dataclasses.replace(BASE, eye="right"),
}
TOLERANCE = {"rtol": 1e-9, "atol": 1e-9, "equal_nan": True}


@pytest.fixture(scope="module")
def ref():
    return loadmat(str(REFERENCE_FILE), squeeze_me=True, struct_as_record=False)["ref"]


@pytest.fixture(scope="module")
def trials():
    return read_gaze_trials(REFERENCE_FILE, "CM")


def close(actual, expected) -> None:
    np.testing.assert_allclose(actual, expected, **TOLERANCE)


@pytest.mark.parametrize("name", list(VARIANTS))
def test_recording_matches_matlab(name, ref, trials):
    expected = getattr(ref.variants, name)
    rec = build_recording(trials, VARIANTS[name])
    close(rec.t, expected.t)
    close(rec.x, expected.x)
    close(rec.y, expected.y)
    close(rec.pupil, expected.p)
    np.testing.assert_array_equal(rec.trial_id, expected.trialId)
    assert rec.sampling_rate == pytest.approx(expected.SamplingRate, rel=1e-12)
    assert np.isnan(rec.x).any()
    if VARIANTS[name].eye == "left":  # the left eye has samples that are invalid in y only
        assert np.isnan(rec.y).sum() > np.isnan(rec.x).sum()


@pytest.mark.parametrize("name", list(VARIANTS))
def test_kinematics_match_matlab(name, ref, trials):
    expected = getattr(ref.variants, name)
    settings = VARIANTS[name]
    kin = compute_kinematics(build_recording(trials, settings), settings)

    np.testing.assert_array_equal(kin.gap_after, expected.gapAfter.astype(bool))
    assert kin.gap_after.sum() == 2  # the pause and the dropped frame

    close(kin.x_deg, expected.x_deg)
    close(kin.y_deg, expected.y_deg)
    close(kin.pupil, expected.pupil)
    close(kin.vx, expected.vx)
    close(kin.vy, expected.vy)
    close(kin.axis_speed(0), expected.speed_x)
    close(kin.axis_speed(1), expected.speed_y)
    close(kin.speed, expected.speed)
    close(kin.axis_acceleration(0), expected.acc_x)
    close(kin.axis_acceleration(1), expected.acc_y)
    close(kin.acceleration, expected.acc)

    assert kin.measurements.theta_x_deg == pytest.approx(expected.ThetaX, rel=1e-12)
    assert kin.measurements.theta_y_deg == pytest.approx(expected.ThetaY, rel=1e-12)
    # the same samples are missing, no more and no fewer
    np.testing.assert_array_equal(np.isnan(kin.speed), np.isnan(expected.speed))


def test_event_numbers_match_matlab(ref, trials):
    settings = VARIANTS["atan_left"]
    rec = build_recording(trials, settings)
    kin = compute_kinematics(rec, settings)
    e = ref.events
    n = e.i1.size
    assert n >= 90

    names = [
        "start_time",
        "end_time",
        "duration",
        "start_value",
        "end_value",
        "delta",
        "amp_x",
        "amp_y",
        "amp_2d",
        "mean_velocity",
        "max_speed",
        "max_acceleration",
        "max_speed_axis",
        "max_acceleration_axis",
    ]
    actual = {name: np.empty(n) for name in names}
    for k in range(n):
        ev = measure_event(
            rec, kin, int(e.i1[k]) - 1, int(e.i2[k]) - 1, int(e.axNum[k]) - 1, "Saccade", 1
        )
        # MATLAB counts samples from 1; the stored pair is always in time order
        assert (ev.start_index + 1, ev.end_index + 1) == tuple(e.TimeInds[k])
        for name in names:
            actual[name][k] = getattr(ev, name)

    close(actual["start_time"], e.Time[:, 0])
    close(actual["end_time"], e.Time[:, 1])
    close(actual["duration"], e.Duration)
    close(actual["start_value"], e.Coordinates[:, 0])
    close(actual["end_value"], e.Coordinates[:, 1])
    close(actual["delta"], e.Delta)
    close(actual["amp_x"], e.AmpX)
    close(actual["amp_y"], e.AmpY)
    close(actual["amp_2d"], e.Amp2D)
    close(actual["mean_velocity"], e.AveVelocity)
    close(actual["max_speed"], e.Max_vel)
    close(actual["max_acceleration"], e.Max_acc)
    close(actual["max_speed_axis"], e.Max_vel_axis)
    close(actual["max_acceleration_axis"], e.Max_acc_axis)
    assert np.isnan(e.Delta).any()  # the awkward cases are really in there
    assert (e.i1 > e.i2).any()


def test_window_layout_matches_matlab(ref, trials):
    rec = build_recording(trials, BASE)
    assert len(ref.windows) >= 6
    for w in ref.windows:
        settings = dataclasses.replace(
            BASE,
            window_seconds=float(w.ZoomWin_s),
            window_overlap_seconds=float(w.WindowOverlap_s),
        )
        layout = WindowLayout.from_settings(rec.n_samples, rec.sampling_rate, settings)
        label = f"{w.ZoomWin_s} s, overlap {w.WindowOverlap_s} s"
        assert layout.samples_per_window == w.samplePerwind, label
        assert layout.step == w.winStep, label
        assert layout.count == w.totalSegments, label
        expected = np.atleast_2d(w.bounds)
        for k in range(layout.count):
            start, stop = layout.bounds(k)
            # MATLAB: first and last sample, counted from 1
            assert (start + 1, stop) == tuple(expected[k]), f"{label}, window {k}"
