"""The labelling session: the labels, the selection in progress, the window on screen.

Python counterpart of the V12 callbacks (``pointSelectCallback``,
``EventCallback``, ``undoButton_Callback``, ``showWindow``). There is no window
here: every rule of the workflow lives in :class:`Session`, so it can be tested
without a mouse, and the window only has to show what the session says.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

import numpy as np

from eyelabel.errors import DataError
from eyelabel.events import AXIS_NAMES, Event, Label, measure_event
from eyelabel.kinematics import Kinematics, compute_kinematics
from eyelabel.recording import Recording, load_recording
from eyelabel.settings import Settings
from eyelabel.windowing import WindowLayout


class ReviewStatus(StrEnum):
    """How far the labelling of one recording is."""

    NOT_STARTED = "Not started"  #: no labels, not marked as reviewed
    IN_PROGRESS = "In progress"  #: has labels, not marked as reviewed
    REVIEWED = "Reviewed"  #: marked by the person labelling; may have no labels


@dataclass(frozen=True)
class Selection:
    """The selection being made: one click (the start) or two (start and end)."""

    first: int
    last: int | None
    axis: int  #: plot of the first click

    @property
    def is_complete(self) -> bool:
        return self.last is not None


@dataclass(frozen=True)
class Outcome:
    """What an action did. ``message`` is for the person; it may be empty."""

    message: str = ""
    changed: bool = False  #: the labels or the review mark changed: time to autosave
    event: Event | None = None  #: the label that was added, replaced or removed


class Session:
    """One recording being labelled.

    Windows are numbered from 0 here, like sample indices; ``window_number``
    and ``Event.window`` count from 1, as shown on screen.
    """

    def __init__(
        self,
        recording: Recording,
        kinematics: Kinematics,
        settings: Settings,
        *,
        clock: Callable[[], datetime] = datetime.now,
    ) -> None:
        self.recording = recording
        self.kinematics = kinematics
        self.settings = settings
        self.layout = WindowLayout.from_settings(
            recording.n_samples, recording.sampling_rate, settings
        )
        self._clock = clock
        self._events: list[Event] = []
        self._pending: Selection | None = None
        self._window = 0
        self._reviewed = False
        self._revision = 0

    @classmethod
    def from_settings(cls, settings: Settings) -> Session:
        """Read the recording named in the settings and start an empty session."""
        recording = load_recording(settings)
        return cls(recording, compute_kinematics(recording, settings), settings)

    # ------------------------------------------------------------------ state
    @property
    def events(self) -> tuple[Event, ...]:
        """The labels, in the order they were made."""
        return tuple(self._events)

    @property
    def pending(self) -> Selection | None:
        return self._pending

    @property
    def revision(self) -> int:
        """Goes up with every change that belongs in the session file."""
        return self._revision

    @property
    def reviewed(self) -> bool:
        return self._reviewed

    @property
    def review_status(self) -> ReviewStatus:
        if self._reviewed:
            return ReviewStatus.REVIEWED
        return ReviewStatus.IN_PROGRESS if self._events else ReviewStatus.NOT_STARTED

    def counts(self) -> dict[str, int]:
        """Number of labels of each type, the types of the settings first."""
        counts = dict.fromkeys(self.settings.event_types, 0)
        for event in self._events:
            counts[event.type] = counts.get(event.type, 0) + 1
        return counts

    def events_overlapping(self, start: int, stop: int) -> tuple[Event, ...]:
        """Labels with at least one sample in ``start..stop-1``."""
        return tuple(e for e in self._events if e.start_index < stop and e.end_index >= start)

    def preview(self) -> Event | None:
        """The numbers of the finished selection, before a type is chosen."""
        pending = self._pending
        if pending is None or pending.last is None:
            return None
        return self._measure(pending.first, pending.last, pending.axis, "Selection", None)

    # ------------------------------------------------------------- navigation
    @property
    def window(self) -> int:
        """Window on screen, counted from 0."""
        return self._window

    @property
    def window_number(self) -> int:
        """Window on screen, counted from 1."""
        return self._window + 1

    @property
    def window_bounds(self) -> tuple[int, int]:
        """First sample and stop (exclusive) of the window on screen."""
        return self.layout.bounds(self._window)

    @property
    def has_next(self) -> bool:
        return self._window < self.layout.count - 1

    @property
    def has_previous(self) -> bool:
        return self._window > 0

    def go_to(self, window: int) -> int:
        """Show a window (counted from 0); the nearest one if it does not exist."""
        self._window = self.layout.clamp(window)
        return self._window

    def next_window(self) -> int:
        return self.go_to(self._window + 1)

    def previous_window(self) -> int:
        return self.go_to(self._window - 1)

    # -------------------------------------------------------------- selection
    def click(self, time: float, axis: int) -> Outcome:
        """A click on a plot at ``time`` seconds.

        Only the time is used, snapped to the nearest sample of the window on
        screen. The first click is the start, the second the end.
        """
        start, stop = self.window_bounds
        nearest = start + int(np.argmin(np.abs(self.recording.t[start:stop] - time)))
        return self.select(nearest, axis)

    def select(self, sample: int, axis: int) -> Outcome:
        """Start a selection at ``sample``, or finish the one in progress."""
        if not 0 <= axis < len(AXIS_NAMES):
            raise ValueError(f"axis must be 0, 1 or 2, not {axis}")
        if not 0 <= sample < self.recording.n_samples:
            raise ValueError(f"sample {sample} is outside 0..{self.recording.n_samples - 1}")
        pending = self._pending
        if pending is None or pending.is_complete:
            self._pending = Selection(int(sample), None, axis)
            return Outcome()
        if sample == pending.first:
            return Outcome("End is the same sample as the start. Click another point.")
        # the earlier sample first, whichever was clicked first
        first, last = sorted((pending.first, int(sample)))
        self._pending = Selection(first, last, pending.axis)
        return Outcome()

    def cancel_selection(self) -> Outcome:
        if self._pending is None:
            return Outcome()
        self._pending = None
        return Outcome("Selection cancelled.")

    # ----------------------------------------------------------------- labels
    def label(self, event_type: str) -> Outcome:
        """Give the finished selection a type. The same samples labelled before
        change their type instead of being stored twice."""
        if event_type not in self.settings.event_types:
            raise ValueError(f"{event_type!r} is not one of the event types of the settings")
        pending = self._pending
        if pending is None or pending.last is None:
            return Outcome("Select a start and an end point first.")

        event = self._measure(
            pending.first,
            pending.last,
            pending.axis,
            event_type,
            self._clock().isoformat(timespec="seconds"),
        )
        message = f"{event_type} saved."
        for position, earlier in enumerate(self._events):
            if (earlier.start_index, earlier.end_index) == (event.start_index, event.end_index):
                message = f"Relabelled {earlier.type} as {event_type}."
                self._events[position] = event
                break
        else:
            self._events.append(event)
        self._pending = None  # a selection is labelled once
        return self._labels_changed(message, event)

    def undo(self) -> Outcome:
        """Clear the selection in progress; without one, remove the last label."""
        if self._pending is not None:
            self._pending = None
            return Outcome("Selection cleared.")
        if not self._events:
            return Outcome("Nothing to undo.")
        event = self._events.pop()
        return self._labels_changed(
            f"Removed {event.type} at {event.start_time:.3f} s (window {event.window}).", event
        )

    def set_reviewed(self, reviewed: bool) -> Outcome:
        """Mark the recording as reviewed (or take the mark away).

        The mark says "these labels are final", so it is also taken away by any
        later change to the labels.
        """
        if reviewed == self._reviewed:
            return Outcome("Already marked as reviewed." if reviewed else "Not marked as reviewed.")
        self._reviewed = reviewed
        self._revision += 1
        return Outcome(
            "Recording marked as reviewed." if reviewed else "Review mark removed.", changed=True
        )

    def restore(
        self,
        labels: Iterable[Label],
        *,
        start_sample: int | None = None,
        reviewed: bool = False,
        keep_windows: bool = True,
    ) -> None:
        """Replace the labels with stored ones, measured again from this recording.

        The numbers therefore always match the current settings. With
        ``start_sample`` the session jumps to the window holding that sample.
        ``keep_windows=False`` is for labels stored with another window length:
        their window numbers are worked out again.
        """
        events = []
        for number, label in enumerate(labels, start=1):
            window = label.window if keep_windows else None
            if window is None:
                window = self.layout.window_starting_at_or_before(label.start_index) + 1
            try:
                events.append(
                    measure_event(
                        self.recording,
                        self.kinematics,
                        label.start_index,
                        label.end_index,
                        label.axis,
                        label.type,
                        window,
                        label.labelled_at,
                    )
                )
            except ValueError as exc:
                raise DataError(f"Label {number} does not fit this recording: {exc}.") from exc
        # nothing is changed until every label has been measured
        self._events = events
        self._pending = None
        self._reviewed = reviewed
        self._revision += 1
        if start_sample is not None:
            self._window = self.layout.window_starting_at_or_before(max(0, start_sample))

    # ---------------------------------------------------------------- helpers
    def _measure(
        self, first: int, last: int, axis: int, event_type: str, labelled_at: str | None
    ) -> Event:
        return measure_event(
            self.recording,
            self.kinematics,
            first,
            last,
            axis,
            event_type,
            self.window_number,
            labelled_at,
        )

    def _labels_changed(self, message: str, event: Event) -> Outcome:
        self._revision += 1
        if self._reviewed:
            self._reviewed = False
            message += " The recording is no longer marked as reviewed."
        return Outcome(message, changed=True, event=event)
