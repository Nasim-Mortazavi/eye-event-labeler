from __future__ import annotations

import json
import math

import numpy as np
import pytest

from eyelabel.events import AXIS_NAMES, Label, measure_event

from .conftest import expected_amplitudes

START, END = 108, 138  # t = 0.90 s and 1.15 s: the saccade lies well inside


def test_saccade_numbers_come_from_the_data(recording, kinematics, settings):
    amp_x, amp_y = expected_amplitudes(settings)
    ev = measure_event(recording, kinematics, START, END, 0, "Saccade", window=1)
    assert ev.type == "Saccade"
    assert (ev.start_index, ev.end_index, ev.axis, ev.window) == (START, END, 0, 1)
    assert ev.axis_name == "X_ax"
    assert ev.duration == pytest.approx(0.25, abs=1e-9)
    assert ev.delta == pytest.approx(amp_x, abs=1e-6)
    assert ev.amp_x == pytest.approx(amp_x, abs=1e-6)
    assert ev.amp_y == pytest.approx(amp_y, abs=1e-6)
    assert ev.amp_2d == pytest.approx(math.hypot(amp_x, amp_y), abs=1e-6)
    assert ev.mean_velocity == pytest.approx(amp_x / 0.25, abs=1e-5)
    assert ev.max_speed == pytest.approx(np.nanmax(kinematics.speed[START : END + 1]))
    assert ev.max_speed > ev.max_speed_axis > 0  # 2D peak exceeds the one-axis peak


def test_right_to_left_selection_is_the_same_event(recording, kinematics):
    forward = measure_event(recording, kinematics, START, END, 1, "Saccade", 1, "t")
    backward = measure_event(recording, kinematics, END, START, 1, "Saccade", 1, "t")
    assert forward == backward


def test_selection_over_invalid_data_gives_nan(recording, kinematics):
    ev = measure_event(recording, kinematics, 500, 515, 0, "Noise", 3)
    for name in ("delta", "amp_2d", "max_speed", "max_acceleration", "max_speed_axis"):
        assert math.isnan(getattr(ev, name)), name
    assert ev.duration > 0


def test_invalid_ends_use_the_nearest_valid_sample(recording, kinematics):
    ev = measure_event(recording, kinematics, 505, 530, 0, "Fixation", 3)
    assert ev.start_value == kinematics.x_deg[520]  # first valid sample after 499..519
    assert ev.end_value == kinematics.x_deg[530]
    ev = measure_event(recording, kinematics, 480, 510, 0, "Fixation", 3)
    assert ev.end_value == kinematics.x_deg[498]


def test_pupil_plot_selection(recording, kinematics):
    ev = measure_event(recording, kinematics, 600, 700, 2, "Noise", 3)
    assert ev.axis_name == "Pupil"
    assert ev.delta == pytest.approx(kinematics.pupil[700] - kinematics.pupil[600])
    assert math.isnan(ev.max_speed_axis)
    assert math.isnan(ev.max_acceleration_axis)
    assert not math.isnan(ev.max_speed)  # the 2D gaze speed is still reported


def test_zero_length_selection_has_no_velocity(recording, kinematics):
    ev = measure_event(recording, kinematics, 200, 200, 0, "Noise", 1)
    assert ev.duration == 0
    assert math.isnan(ev.mean_velocity)


@pytest.mark.parametrize(("first", "last", "axis"), [(-1, 5, 0), (0, 10**6, 0), (0, 5, 3)])
def test_impossible_selections_are_refused(recording, kinematics, first, last, axis):
    with pytest.raises(ValueError):
        measure_event(recording, kinematics, first, last, axis, "Saccade", 1)


def test_event_is_json_ready_and_immutable(recording, kinematics):
    ev = measure_event(recording, kinematics, START, END, 0, "Saccade", 1)
    data = json.loads(json.dumps(ev.to_dict()))
    assert data["type"] == "Saccade"
    assert data["start_index"] == START
    assert ev.labelled_at is None  # measuring does not stamp the time; the session does
    with pytest.raises(AttributeError):
        ev.type = "Noise"  # type: ignore[misc]
    assert len(AXIS_NAMES) == 3


def test_label_is_the_decision_without_the_numbers(recording, kinematics):
    ev = measure_event(recording, kinematics, START, END, 1, "Saccade", 2, "2026-12-02T09:30:00")
    assert ev.label == Label("Saccade", START, END, 1, 2, "2026-12-02T09:30:00")
