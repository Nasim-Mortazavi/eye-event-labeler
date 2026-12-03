"""Filter the gaze, convert it to degrees, and take velocity and acceleration.

Python counterpart of ``computeKinematics_v12.m``; the numbers agree with
MATLAB to rounding error (see ``tests/test_matlab_parity.py``).

A *run* is a stretch of valid samples with no time gap inside it. Filtering
and differentiation are done run by run, so an invalid sample or a pause in
the recording never leaks into its neighbours. Every output has one value per
sample of the recording.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from eyelabel.recording import Recording
from eyelabel.settings import Settings

#: Index of each trace, as used by the three plots.
AXIS_X, AXIS_Y, AXIS_PUPIL = 0, 1, 2


@dataclass(frozen=True)
class Measurements:
    """The geometry and filter values the numbers were computed with."""

    monitor_width_cm: float
    monitor_height_cm: float
    eye_monitor_distance_cm: float
    theta_x_deg: float  #: full horizontal angle of the screen
    theta_y_deg: float  #: full vertical angle of the screen
    degree_conversion: str
    sgolay_order: int
    sgolay_window: int


@dataclass(frozen=True)
class Kinematics:
    """Filtered position and its derivatives. NaN where the gaze is invalid."""

    x_deg: np.ndarray  #: horizontal position, degrees
    y_deg: np.ndarray  #: vertical position, degrees (positive = down)
    pupil: np.ndarray  #: filtered pupil size
    vx: np.ndarray  #: signed horizontal velocity, deg/s
    vy: np.ndarray  #: signed vertical velocity, deg/s
    ax: np.ndarray  #: signed horizontal acceleration, deg/s^2
    ay: np.ndarray  #: signed vertical acceleration, deg/s^2
    speed: np.ndarray  #: 2D speed, deg/s
    acceleration: np.ndarray  #: 2D acceleration, deg/s^2
    gap_after: np.ndarray  #: True where samples k and k+1 must not be joined
    measurements: Measurements

    def position(self, axis: int) -> np.ndarray:
        """The trace shown in plot ``axis``: x, y or pupil."""
        return (self.x_deg, self.y_deg, self.pupil)[axis]

    def axis_speed(self, axis: int) -> np.ndarray:
        """Speed along one gaze axis (absolute value), deg/s."""
        return np.abs((self.vx, self.vy)[axis])

    def axis_acceleration(self, axis: int) -> np.ndarray:
        """Absolute acceleration along one gaze axis, deg/s^2."""
        return np.abs((self.ax, self.ay)[axis])


def compute_kinematics(recording: Recording, settings: Settings) -> Kinematics:
    """Run once per recording: filter, convert to degrees, differentiate."""
    t = recording.t
    gap_after = find_gaps(t, settings.gap_factor)

    order, window = settings.sgolay_order, settings.sgolay_window
    x_filtered = _filter_runs(recording.x, gap_after, order, window)
    y_filtered = _filter_runs(recording.y, gap_after, order, window)
    pupil = _filter_runs(recording.pupil, gap_after, order, window)

    width = settings.monitor_width_cm
    height = settings.monitor_height_cm
    distance = settings.eye_monitor_distance_cm
    theta_x = float(np.degrees(2 * np.arctan(width / (2 * distance))))
    theta_y = float(np.degrees(2 * np.arctan(height / (2 * distance))))

    if settings.degree_conversion == "atan":  # exact; 0 deg is the screen centre
        x_deg = np.degrees(np.arctan((x_filtered - 0.5) * width / distance))
        y_deg = np.degrees(np.arctan((y_filtered - 0.5) * height / distance))
    else:  # "linear", the V11 behaviour
        x_deg = x_filtered * theta_x
        y_deg = y_filtered * theta_y

    vx = _differentiate_runs(x_deg, t, gap_after)
    vy = _differentiate_runs(y_deg, t, gap_after)
    ax = _differentiate_runs(vx, t, gap_after)
    ay = _differentiate_runs(vy, t, gap_after)

    return Kinematics(
        x_deg=x_deg,
        y_deg=y_deg,
        pupil=pupil,
        vx=vx,
        vy=vy,
        ax=ax,
        ay=ay,
        speed=np.hypot(vx, vy),
        acceleration=np.hypot(ax, ay),
        gap_after=gap_after,
        measurements=Measurements(
            monitor_width_cm=width,
            monitor_height_cm=height,
            eye_monitor_distance_cm=distance,
            theta_x_deg=theta_x,
            theta_y_deg=theta_y,
            degree_conversion=settings.degree_conversion,
            sgolay_order=order,
            sgolay_window=window,
        ),
    )


def find_gaps(t: np.ndarray, gap_factor: float) -> np.ndarray:
    """True at sample k when the step to sample k+1 is a gap.

    A gap is a step longer than ``gap_factor`` times the median step, or one
    that does not move forward in time. The last sample is never a gap.
    """
    gap_after = np.zeros(t.size, dtype=bool)
    if t.size < 2:
        return gap_after
    steps = np.diff(t)
    median_step = np.median(steps[steps > 0])
    gap_after[:-1] = (steps > gap_factor * median_step) | (steps <= 0)
    return gap_after


def _find_runs(values: np.ndarray, gap_after: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Start and stop (exclusive) of every run of valid samples without a gap."""
    if values.size == 0:
        empty = np.empty(0, dtype=np.intp)
        return empty, empty
    valid = ~np.isnan(values)
    breaks = gap_after[:-1]  # break between sample k and k+1
    starts = valid & np.concatenate(([True], ~valid[:-1] | breaks))
    ends = valid & np.concatenate((~valid[1:] | breaks, [True]))
    return np.flatnonzero(starts), np.flatnonzero(ends) + 1


def _filter_runs(values: np.ndarray, gap_after: np.ndarray, order: int, window: int) -> np.ndarray:
    """Savitzky-Golay filter inside each run; shorter runs keep their raw samples."""
    # Loaded here, not at the top: scipy.signal takes seconds to load, and the
    # window should not open that much later for it.
    from scipy.signal import savgol_filter

    out = np.full(values.shape, np.nan)
    for start, stop in zip(*_find_runs(values, gap_after), strict=True):
        segment = values[start:stop]
        if stop - start >= window:
            # mode="interp" fits the polynomial to the first and last window,
            # which is what MATLAB's sgolayfilt does at the two ends.
            out[start:stop] = savgol_filter(segment, window, order, mode="interp")
        else:
            out[start:stop] = segment
    return out


def _differentiate_runs(values: np.ndarray, t: np.ndarray, gap_after: np.ndarray) -> np.ndarray:
    """Time derivative inside each run.

    Central difference in the interior, so the result belongs to the sample it
    is stored at; one-sided difference at the two ends of a run. A run of a
    single sample has no derivative and stays NaN.
    """
    out = np.full(values.shape, np.nan)
    for start, stop in zip(*_find_runs(values, gap_after), strict=True):
        n = stop - start
        if n < 2:
            continue
        v = values[start:stop]
        tt = t[start:stop]
        d = np.empty(n)
        d[0] = (v[1] - v[0]) / (tt[1] - tt[0])
        d[-1] = (v[-1] - v[-2]) / (tt[-1] - tt[-2])
        if n >= 3:
            d[1:-1] = (v[2:] - v[:-2]) / (tt[2:] - tt[:-2])
        out[start:stop] = d
    return out
