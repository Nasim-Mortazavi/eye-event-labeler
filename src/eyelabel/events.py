"""A labelled eye event and the numbers measured for it.

Python counterpart of ``eventMetrics_v12.m``. Every number comes from the data
between the two selected samples, never from where the mouse was.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np

from eyelabel.kinematics import AXIS_PUPIL, Kinematics
from eyelabel.recording import Recording

#: Name of each plot, as stored with an event (same names as V11/V12).
AXIS_NAMES: tuple[str, ...] = ("X_ax", "Y_ax", "Pupil")


@dataclass(frozen=True)
class Label:
    """What the person labelling decided: which samples, on which plot, which type.

    An :class:`Event` is a label plus the numbers measured for it. Only the
    label has to be kept; the numbers can be measured again at any time.
    """

    type: str
    start_index: int
    end_index: int  #: last sample of the event (inclusive)
    axis: int  #: 0 = x, 1 = y, 2 = pupil
    window: int | None = None  #: window it was labelled in, counted from 1; None if unknown
    labelled_at: str | None = None  #: local time, ISO 8601; None if unknown


@dataclass(frozen=True)
class Event:
    """One labelled stretch of the recording.

    Sample indices count from 0 and ``end_index`` is the last sample of the
    event (inclusive). Angles are in degrees, times in seconds.
    """

    type: str
    start_index: int
    end_index: int
    axis: int  #: plot the selection was made on: 0 = x, 1 = y, 2 = pupil
    start_time: float
    end_time: float
    duration: float
    start_value: float  #: trace value on the selected plot at the start
    end_value: float  #: trace value on the selected plot at the end
    delta: float  #: end_value - start_value (deg, or pupil units)
    amp_x: float  #: end - start in x, deg
    amp_y: float  #: end - start in y, deg
    amp_2d: float  #: straight-line amplitude, deg
    mean_velocity: float  #: delta / duration
    max_speed: float  #: peak 2D speed, deg/s
    max_acceleration: float  #: peak 2D acceleration, deg/s^2
    max_speed_axis: float  #: peak speed on the selected axis only (NaN for pupil)
    max_acceleration_axis: float  #: peak acceleration on the selected axis only
    window: int  #: window on screen when it was labelled, counted from 1
    labelled_at: str | None  #: local time, ISO 8601; None if unknown (old label files)

    @property
    def axis_name(self) -> str:
        return AXIS_NAMES[self.axis]

    @property
    def label(self) -> Label:
        """The decision behind this event, without the measured numbers."""
        return Label(
            type=self.type,
            start_index=self.start_index,
            end_index=self.end_index,
            axis=self.axis,
            window=self.window,
            labelled_at=self.labelled_at,
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def measure_event(
    recording: Recording,
    kinematics: Kinematics,
    first: int,
    last: int,
    axis: int,
    event_type: str,
    window: int,
    labelled_at: str | None = None,
) -> Event:
    """Measure the event between samples ``first`` and ``last`` (either order).

    If the first or last sample is invalid, the nearest valid sample inside
    the selection is used for the amplitudes. ``labelled_at`` is stored as
    given; the session fills it in when a label is made.
    """
    if not 0 <= axis < len(AXIS_NAMES):
        raise ValueError(f"axis must be 0, 1 or 2, not {axis}")
    n = recording.n_samples
    if not (0 <= first < n and 0 <= last < n):
        raise ValueError(f"samples {first} and {last} must lie in 0..{n - 1}")
    if first > last:
        first, last = last, first  # selected right-to-left: same event
    span = slice(first, last + 1)

    start_value, end_value = _first_last_valid(kinematics.position(axis)[span])
    x_start, x_end = _first_last_valid(kinematics.x_deg[span])
    y_start, y_end = _first_last_valid(kinematics.y_deg[span])

    start_time = float(recording.t[first])
    end_time = float(recording.t[last])
    duration = end_time - start_time
    delta = end_value - start_value
    amp_x = x_end - x_start
    amp_y = y_end - y_start

    if axis == AXIS_PUPIL:  # pupil plot: no gaze axis was selected
        max_speed_axis = max_acceleration_axis = math.nan
    else:
        max_speed_axis = _max_ignoring_nan(kinematics.axis_speed(axis)[span])
        max_acceleration_axis = _max_ignoring_nan(kinematics.axis_acceleration(axis)[span])

    return Event(
        type=event_type,
        start_index=int(first),
        end_index=int(last),
        axis=int(axis),
        start_time=start_time,
        end_time=end_time,
        duration=duration,
        start_value=start_value,
        end_value=end_value,
        delta=delta,
        amp_x=amp_x,
        amp_y=amp_y,
        amp_2d=math.hypot(amp_x, amp_y),
        mean_velocity=delta / duration if duration > 0 else math.nan,
        max_speed=_max_ignoring_nan(kinematics.speed[span]),
        max_acceleration=_max_ignoring_nan(kinematics.acceleration[span]),
        max_speed_axis=max_speed_axis,
        max_acceleration_axis=max_acceleration_axis,
        window=int(window),
        labelled_at=labelled_at,
    )


def _first_last_valid(values: np.ndarray) -> tuple[float, float]:
    valid = np.flatnonzero(~np.isnan(values))
    if valid.size == 0:
        return math.nan, math.nan
    return float(values[valid[0]]), float(values[valid[-1]])


def _max_ignoring_nan(values: np.ndarray) -> float:
    valid = values[~np.isnan(values)]
    return float(valid.max()) if valid.size else math.nan
