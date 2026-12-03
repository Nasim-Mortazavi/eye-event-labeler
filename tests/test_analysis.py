"""The numbers behind the analysis plots.

``tests/data/matlab_v12_main_sequence.mat`` was written by MATLAB R2023b running
``mainSequencePlot_v12`` on eight sets of made-up events
(``tools/make_analysis_reference.m``). The Python analysis must plot the same
events, leave the same ones out of the fit and find the same line.
"""

from __future__ import annotations

import math

import numpy as np
import pytest
from scipy.io import loadmat

from eyelabel.analysis import close_up, main_sequence
from eyelabel.events import Event
from eyelabel.session import Session

from .conftest import DATA_DIR

MAIN_SEQUENCE_FILE = DATA_DIR / "matlab_v12_main_sequence.mat"
SET_NAMES = (
    "one wild point",
    "scatter only",
    "two events",
    "same amplitude",
    "several wild points",
    "three events",
    "none of the type",
    "missing speeds",
)


def event(kind: str, amplitude: float, peak_speed: float) -> Event:
    """An event of which only type, amplitude and peak speed matter."""
    return Event(
        type=kind,
        start_index=0,
        end_index=1,
        axis=0,
        start_time=0.0,
        end_time=0.1,
        duration=0.1,
        start_value=0.0,
        end_value=0.0,
        delta=0.0,
        amp_x=0.0,
        amp_y=0.0,
        amp_2d=float(amplitude),
        mean_velocity=0.0,
        max_speed=float(peak_speed),
        max_acceleration=0.0,
        max_speed_axis=0.0,
        max_acceleration_axis=0.0,
        window=1,
        labelled_at=None,
    )


@pytest.fixture(scope="module")
def matlab_sets() -> dict:
    cases = loadmat(str(MAIN_SEQUENCE_FILE), squeeze_me=True, struct_as_record=False)["cases"]
    return {str(case.name): case for case in cases}


def test_the_reference_file_holds_the_sets_tested_here(matlab_sets):
    assert tuple(matlab_sets) == SET_NAMES


@pytest.mark.parametrize("name", SET_NAMES)
def test_main_sequence_matches_matlab(matlab_sets, name):
    case = matlab_sets[name]
    amplitude, peak_speed = np.atleast_1d(case.amp), np.atleast_1d(case.vel)
    of_type = np.atleast_1d(case.isType).astype(bool)
    events = [
        event("Saccade" if wanted else "OKN", a, v)
        for a, v, wanted in zip(amplitude, peak_speed, of_type, strict=True)
    ]

    result = main_sequence(events, "Saccade")

    np.testing.assert_allclose(result.amplitude, np.atleast_1d(case.outAmp), rtol=1e-12)
    np.testing.assert_allclose(result.peak_speed, np.atleast_1d(case.outVel), rtol=1e-12)
    np.testing.assert_array_equal(result.is_outlier, np.atleast_1d(case.isOutlier).astype(bool))
    matlab_fit = np.atleast_1d(case.fit).astype(float)
    if matlab_fit.size == 0:
        assert result.fit is None
    else:
        np.testing.assert_allclose(result.fit, matlab_fit, rtol=1e-9)


def test_main_sequence_counts_what_is_plotted_and_what_is_not(matlab_sets):
    case = matlab_sets["one wild point"]
    events = [
        event("Saccade" if wanted else "OKN", a, v)
        for a, v, wanted in zip(case.amp, case.vel, case.isType.astype(bool), strict=True)
    ]
    result = main_sequence(events, "Saccade")
    assert (result.count, result.outlier_count, result.unmeasured) == (12, 1, 1)
    assert result.is_outlier[5]  # the wild point
    slope, intercept = result.fit
    assert abs(slope - 30) < 0.5  # the line the made-up events lie on
    assert abs(intercept - 50) < 2

    (low, high), (speed_low, speed_high) = result.line()
    assert (low, high) == (3.0, 14.0)  # from the smallest to the largest amplitude
    assert speed_low == pytest.approx(slope * 3 + intercept)
    assert speed_high == pytest.approx(slope * 14 + intercept)

    other = main_sequence(events, "OKN")  # two events: plotted, but no line
    assert (other.count, other.fit, other.line()) == (2, None, None)
    assert main_sequence(events, "Smooth").count == 0
    assert main_sequence([], "Saccade").count == 0


def test_an_outlier_is_kept_when_too_little_would_be_left():
    # Five equal events, one faster and one larger. The last two are far from the
    # rest, but without them only one amplitude is left: no second fit, nothing left out.
    events = [event("Saccade", 2, 100)] * 5 + [event("Saccade", 2, 200), event("Saccade", 9, 400)]
    result = main_sequence(events, "Saccade")
    assert result.fit is not None
    assert not result.is_outlier.any()

    # with several amplitudes left, the one far from the line is left out
    amplitudes = (2, 2.5, 3, 3.5, 4, 3, 9, 8)
    speeds = (100, 120, 140, 160, 180, 300, 380, 340)
    events = [event("Saccade", a, v) for a, v in zip(amplitudes, speeds, strict=True)]
    result = main_sequence(events, "Saccade")
    assert result.is_outlier.tolist() == [False] * 5 + [True, False, False]


# ------------------------------------------------------------------ close-up
def test_close_up_holds_the_samples_of_the_event(session: Session):
    session.select(118, 0)  # the made-up saccade runs from 1.00 to 1.05 s (samples 120..126)
    session.select(128, 0)
    session.label("Saccade")
    event_ = session.events[0]

    shown = close_up(session.recording, session.kinematics, event_)

    assert shown.event is event_
    assert shown.t.size == shown.position.size == shown.speed.size == 11
    np.testing.assert_array_equal(shown.t, session.recording.t[118:129])
    np.testing.assert_array_equal(shown.position, session.kinematics.x_deg[118:129])
    assert shown.peak_speed == pytest.approx(event_.max_speed)
    assert 1.0 < shown.peak_time < 1.05
    assert shown.mid_time == pytest.approx((event_.start_time + event_.end_time) / 2)
    assert not shown.gap_after.any()


def test_close_up_shows_the_plot_the_event_was_selected_on(session: Session):
    session.select(600, 2)
    session.select(700, 2)
    session.label("Fixation")
    shown = close_up(session.recording, session.kinematics, session.events[0])
    np.testing.assert_array_equal(shown.position, session.kinematics.pupil[600:701])


def test_close_up_over_invalid_data_has_no_peak(session: Session):
    session.go_to(2)
    session.select(502, 0)
    session.select(512, 0)
    session.label("Noise")
    event_ = session.events[0]
    assert math.isnan(event_.max_speed)
    shown = close_up(session.recording, session.kinematics, event_)
    assert shown.peak_time is None
    assert shown.peak_speed is None
    assert np.isnan(shown.speed).all()
