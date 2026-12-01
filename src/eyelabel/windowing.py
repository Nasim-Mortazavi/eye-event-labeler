"""How the recording is cut into the windows shown on screen."""

from __future__ import annotations

import math
from dataclasses import dataclass

from eyelabel.settings import Settings


@dataclass(frozen=True)
class WindowLayout:
    """Fixed-length windows over the recording, optionally overlapping.

    Windows are numbered from 0 here; the screen shows them counted from 1.
    """

    n_samples: int
    samples_per_window: int
    step: int  #: samples from the start of one window to the start of the next
    count: int

    @classmethod
    def from_settings(
        cls, n_samples: int, sampling_rate: float, settings: Settings
    ) -> WindowLayout:
        samples_per_window = max(2, _round_half_up(settings.window_seconds * sampling_rate))
        overlap = _round_half_up(settings.window_overlap_seconds * sampling_rate)
        overlap = min(max(overlap, 0), samples_per_window - 1)
        step = samples_per_window - overlap
        count = max(1, math.ceil((n_samples - overlap) / step))
        return cls(n_samples, samples_per_window, step, count)

    def clamp(self, window: int) -> int:
        """The nearest existing window."""
        return max(0, min(self.count - 1, int(window)))

    def bounds(self, window: int) -> tuple[int, int]:
        """First sample and stop (exclusive) of a window."""
        if not 0 <= window < self.count:
            raise IndexError(f"window {window} is outside 0..{self.count - 1}")
        start = window * self.step
        return start, min(start + self.samples_per_window, self.n_samples)

    def window_starting_at_or_before(self, sample: int) -> int:
        """The last window that starts at or before a sample."""
        return self.clamp(sample // self.step)


def _round_half_up(value: float) -> int:
    """Round like MATLAB's round() for positive numbers (Python rounds half to even)."""
    whole = math.floor(value)
    return whole + 1 if value - whole >= 0.5 else whole
