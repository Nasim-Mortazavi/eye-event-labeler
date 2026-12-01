from __future__ import annotations

import dataclasses

import numpy as np
import pytest

from eyelabel.kinematics import (
    _differentiate_runs,
    _filter_runs,
    _find_runs,
    compute_kinematics,
    find_gaps,
)

from .conftest import INVALID, N_INVALID, N_SAMPLES, SAMPLES_PER_TRIAL


def test_every_output_lines_up_with_time(kinematics):
    for name in ("x_deg", "y_deg", "pupil", "vx", "vy", "ax", "ay", "speed", "acceleration"):
        assert getattr(kinematics, name).shape == (N_SAMPLES,), name
    assert kinematics.gap_after.shape == (N_SAMPLES,)


def test_invalid_samples_do_not_spread(kinematics):
    for name in ("x_deg", "y_deg", "pupil", "speed", "acceleration"):
        missing = np.isnan(getattr(kinematics, name))
        assert np.count_nonzero(missing) == N_INVALID, name
        assert missing[INVALID].all(), name


def test_the_pause_is_found_and_not_differentiated_across(kinematics):
    gap = 2 * SAMPLES_PER_TRIAL - 1  # last sample before the pause
    assert np.flatnonzero(kinematics.gap_after).tolist() == [gap]
    assert np.nanmax(kinematics.speed[gap - 3 : gap + 5]) < 1e-6


def test_peak_speed_is_at_the_middle_of_the_saccade(recording, kinematics):
    peak = int(np.nanargmax(kinematics.speed))
    assert recording.t[peak] == pytest.approx(1.025, abs=1e-9)


def test_linear_conversion_is_the_v11_formula(recording, settings):
    kin = compute_kinematics(recording, dataclasses.replace(settings, degree_conversion="linear"))
    assert kin.x_deg[9] == pytest.approx(0.40 * kin.measurements.theta_x_deg, abs=1e-9)
    assert kin.measurements.degree_conversion == "linear"


def test_exact_conversion_puts_zero_at_the_screen_centre(kinematics):
    assert kinematics.y_deg[9] == pytest.approx(0.0, abs=1e-9)  # y = 0.5 before the saccade
    assert kinematics.x_deg[9] < 0  # x = 0.40 is left of centre


def test_measurements_record_what_was_used(kinematics, settings):
    m = kinematics.measurements
    assert m.eye_monitor_distance_cm == settings.eye_monitor_distance_cm == 58
    assert m.theta_x_deg == pytest.approx(np.degrees(2 * np.arctan(54 / (2 * 58))))
    assert (m.sgolay_order, m.sgolay_window) == (2, 11)


def test_axis_helpers(kinematics):
    np.testing.assert_array_equal(kinematics.position(0), kinematics.x_deg)
    np.testing.assert_array_equal(kinematics.position(2), kinematics.pupil)
    np.testing.assert_array_equal(kinematics.axis_speed(1), np.abs(kinematics.vy))
    np.testing.assert_array_equal(kinematics.axis_acceleration(0), np.abs(kinematics.ax))


# ------------------------------------------------------------- building blocks
def test_find_gaps():
    t = np.array([0.0, 0.1, 0.2, 0.5, 0.6, 0.6, 0.7])
    assert find_gaps(t, 1.5).tolist() == [False, False, True, False, True, False, False]
    assert find_gaps(np.array([1.0]), 1.5).tolist() == [False]


def test_find_runs_splits_at_nan_and_at_gaps():
    nan = np.nan
    values = np.array([nan, 1.0, 2.0, nan, 3.0, 4.0, 5.0, 6.0, nan])
    gap_after = np.zeros(9, dtype=bool)
    gap_after[5] = True  # between samples 5 and 6
    starts, stops = _find_runs(values, gap_after)
    assert list(zip(starts.tolist(), stops.tolist(), strict=True)) == [(1, 3), (4, 6), (6, 8)]
    assert _find_runs(np.empty(0), np.empty(0, dtype=bool))[0].size == 0


def test_runs_shorter_than_the_filter_keep_raw_samples():
    rng = np.random.default_rng(0)
    values = rng.normal(size=40)
    values[10] = np.nan  # run of 10 (too short for an 11-sample filter), then 29
    out = _filter_runs(values, np.zeros(40, dtype=bool), order=2, window=11)
    np.testing.assert_array_equal(out[:10], values[:10])
    assert np.isnan(out[10])
    assert not np.allclose(out[11:], values[11:])


def test_filter_leaves_a_parabola_unchanged():
    t = np.linspace(0, 1, 50)
    values = 3 * t**2 - t + 2  # order-2 filter reproduces an order-2 curve
    out = _filter_runs(values, np.zeros(50, dtype=bool), order=2, window=11)
    np.testing.assert_allclose(out, values, atol=1e-12)


def test_derivative_is_aligned_with_its_sample():
    t = np.arange(20) * 0.01
    values = t**2
    d = _differentiate_runs(values, t, np.zeros(20, dtype=bool))
    np.testing.assert_allclose(d[1:-1], 2 * t[1:-1], atol=1e-12)  # central: exact here
    assert d[0] == pytest.approx((values[1] - values[0]) / 0.01)
    assert d[-1] == pytest.approx((values[-1] - values[-2]) / 0.01)


def test_single_sample_run_has_no_derivative():
    nan = np.nan
    values = np.array([nan, 5.0, nan, 1.0, 2.0])
    t = np.arange(5) * 0.1
    d = _differentiate_runs(values, t, np.zeros(5, dtype=bool))
    assert np.isnan(d[:3]).all()
    np.testing.assert_allclose(d[3:], [10.0, 10.0])
