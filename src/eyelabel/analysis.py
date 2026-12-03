"""The numbers behind the two analysis plots.

Python counterpart of ``mainSequencePlot_v12.m`` and ``plotButton_Callback_v12.m``.
Nothing is drawn here: the window, the tests and other scripts get the values.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np

from eyelabel.events import Event
from eyelabel.kinematics import Kinematics
from eyelabel.recording import Recording

#: MAD of normally distributed values times this is their standard deviation
#: (MATLAB: -1 / (sqrt(2) * erfcinv(3/2))).
_MAD_TO_SIGMA = 1.482602218505602
_OUTLIER_LIMIT = 3.0  # scaled MADs from the median, the default of MATLAB's isoutlier
_MIN_POINTS_FOR_FIT = 3


# ------------------------------------------------- peak speed against amplitude
@dataclass(frozen=True)
class MainSequence:
    """Peak 2D speed against 2D amplitude for the events of one type."""

    event_type: str
    amplitude: np.ndarray  #: 2D amplitude of each event, deg
    peak_speed: np.ndarray  #: peak 2D speed of each event, deg/s
    is_outlier: np.ndarray  #: True for events left out of the fitted line
    fit: tuple[float, float] | None  #: slope (1/s) and intercept (deg/s); None: no line
    unmeasured: int  #: events of this type left out because a number is missing

    @property
    def count(self) -> int:
        """Events plotted, the ones left out of the fit included."""
        return int(self.amplitude.size)

    @property
    def outlier_count(self) -> int:
        return int(np.count_nonzero(self.is_outlier))

    def line(self) -> tuple[tuple[float, float], tuple[float, float]] | None:
        """The fitted line from the smallest to the largest amplitude: (xs, ys)."""
        if self.fit is None:
            return None
        slope, intercept = self.fit
        low, high = float(self.amplitude.min()), float(self.amplitude.max())
        return (low, high), (slope * low + intercept, slope * high + intercept)


def main_sequence(events: Iterable[Event], event_type: str) -> MainSequence:
    """Peak speed against amplitude of the ``event_type`` events, with a fitted line.

    A straight line is fitted. Events whose distance from the line is an
    outlier (more than 3 scaled MAD from the median distance) are marked and
    the line is fitted again without them. Events over invalid data have no
    amplitude or speed and are counted in ``unmeasured``.
    """
    chosen = [event for event in events if event.type == event_type]
    amplitude = np.array([event.amp_2d for event in chosen], dtype=float)
    peak_speed = np.array([event.max_speed for event in chosen], dtype=float)
    measured = np.isfinite(amplitude) & np.isfinite(peak_speed)
    amplitude, peak_speed = amplitude[measured], peak_speed[measured]

    is_outlier = np.zeros(amplitude.size, dtype=bool)
    fit: tuple[float, float] | None = None
    if _can_fit(amplitude):
        slope, intercept = np.polyfit(amplitude, peak_speed, 1)
        distance = peak_speed - (slope * amplitude + intercept)
        candidates = _is_outlier(distance)
        if candidates.any() and _can_fit(amplitude[~candidates], minimum=2):
            is_outlier = candidates
            slope, intercept = np.polyfit(amplitude[~is_outlier], peak_speed[~is_outlier], 1)
        fit = (float(slope), float(intercept))

    return MainSequence(
        event_type=event_type,
        amplitude=amplitude,
        peak_speed=peak_speed,
        is_outlier=is_outlier,
        fit=fit,
        unmeasured=len(chosen) - int(amplitude.size),
    )


def _can_fit(amplitude: np.ndarray, minimum: int = _MIN_POINTS_FOR_FIT) -> bool:
    """A line needs enough events, and at least two different amplitudes."""
    return amplitude.size >= minimum and np.unique(amplitude).size >= 2


def _is_outlier(values: np.ndarray) -> np.ndarray:
    """MATLAB's ``isoutlier(values)``: more than 3 scaled MAD from the median."""
    centre = np.median(values)
    scaled_mad = _MAD_TO_SIGMA * np.median(np.abs(values - centre))
    return np.abs(values - centre) > _OUTLIER_LIMIT * scaled_mad


# -------------------------------------------------------- one event, close up
@dataclass(frozen=True)
class CloseUp:
    """One event at full size: the trace of its plot and the 2D speed."""

    event: Event
    t: np.ndarray  #: seconds
    position: np.ndarray  #: filtered trace of the plot the event was selected on
    speed: np.ndarray  #: 2D speed, deg/s
    gap_after: np.ndarray  #: True where a sample and the next must not be joined
    peak_time: float | None  #: where the speed is highest; None without valid speed
    peak_speed: float | None
    mid_time: float  #: half way between the first and the last sample


def close_up(recording: Recording, kinematics: Kinematics, event: Event) -> CloseUp:
    """The samples of ``event``, for the close-up plot."""
    span = slice(event.start_index, event.end_index + 1)
    t = recording.t[span]
    speed = kinematics.speed[span]
    peak_time = peak_speed = None
    if not np.isnan(speed).all():
        peak = int(np.nanargmax(speed))
        peak_time, peak_speed = float(t[peak]), float(speed[peak])
    return CloseUp(
        event=event,
        t=t,
        position=kinematics.position(event.axis)[span],
        speed=speed,
        gap_after=kinematics.gap_after[span],
        peak_time=peak_time,
        peak_speed=peak_speed,
        mid_time=(event.start_time + event.end_time) / 2,
    )
