"""Bring labels made with the MATLAB GUI (V10, V11 or V12) into a session.

An old label file is a ``.mat`` with the variable ``data`` (or ``tempData``).
V10/V11 kept one list per event type (``saccadePoints``, ``smoothPoints``, ...)
next to the whole recording and the GUI handles; V12 added one ordered list,
``events``.

Only three things are taken from an old label: its type, its two sample
numbers and the plot it was selected on. Every number is measured again from
the recording, because the V11 numbers came from the mouse position and from
velocities that were one sample early. Before that, each label is checked:

* the old time axis must be the time axis of the recording loaded now;
* a label saved twice is kept once;
* a selection made right to left is put in order;
* the same samples in two lists (two buttons pressed for one selection) keep
  the first type, and the conflict is reported;
* a label that cannot be used (no samples, one sample, outside the recording)
  is left out, with the reason.

The old file is only read, never changed.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

from eyelabel import matfile
from eyelabel.errors import DataError
from eyelabel.events import AXIS_NAMES, Label
from eyelabel.recording import Recording
from eyelabel.session import Session
from eyelabel.storage import SessionStore

log = logging.getLogger(__name__)

_VARIABLES = ("tempData", "data")  # the order V11's own Load&Jump tried them in
_LIST_SUFFIX = "Points"
_NOT_A_LABEL_LIST = "selectedPoints"  # every selection ever made, labelled or not
_TIME_TOLERANCE_S = 1e-6


@dataclass(frozen=True)
class LegacyLabel:
    """One label as stored in the old file, before any checking."""

    type: str
    origin: str  #: where it was in the file, for messages: "Saccade #3"
    samples: tuple[int, int] | None  #: counted from 1, in the order clicked
    axis: int | None  #: 1 = x, 2 = y, 3 = pupil
    times: tuple[float, float] | None  #: seconds, as stored
    window: int | None = None
    labelled_at: str | None = None


@dataclass(frozen=True)
class LegacyFile:
    """What was found in an old label file."""

    path: Path
    version: str  #: "V12", or "V11" for everything older
    labels: tuple[LegacyLabel, ...]
    in_label_order: bool  #: the file kept the order the labels were made in
    time_axis: np.ndarray | None = None  #: time of every sample, if saved with the labels
    n_samples: int | None = None
    subject_id: str | None = None
    window_layout: tuple[int, int] | None = None  #: samples per window, step
    start_sample: int | None = None  #: first sample (from 0) of the window on screen
    other_lists: tuple[str, ...] = ()  #: lists that match no event type of the settings


@dataclass(frozen=True)
class ImportReport:
    """The result of an import: the usable labels and what was done to the rest."""

    source: Path
    version: str
    found: int
    labels: tuple[Label, ...]
    duplicates: int = 0
    reordered: int = 0
    conflicts: tuple[str, ...] = ()
    skipped: tuple[str, ...] = ()
    other_lists: tuple[str, ...] = ()
    start_sample: int | None = None
    session_file: Path | None = None

    def summary(self) -> str:
        """A few plain lines saying what happened to every label of the file."""
        lines = [
            f"{len(self.labels)} of {self.found} label(s) imported from "
            f"{self.source.name} ({self.version} format)."
        ]
        counts: dict[str, int] = {}
        for label in self.labels:
            counts[label.type] = counts.get(label.type, 0) + 1
        if counts:
            ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
            lines.append("  " + ", ".join(f"{name} {count}" for name, count in ordered))
        if self.duplicates:
            lines.append(f"  {self.duplicates} saved more than once: kept once")
        if self.reordered:
            lines.append(f"  {self.reordered} selected right to left: put in order")
        lines.extend(f"  conflict: {text}" for text in self.conflicts)
        lines.extend(f"  left out: {text}" for text in self.skipped)
        lines.extend(
            f"  list {name} matches no event type of the settings: not imported"
            for name in self.other_lists
        )
        if self.labels:
            lines.append("  All numbers were measured again from the recording.")
        if self.session_file is not None:
            lines.append(f"Session file: {self.session_file}")
        return "\n".join(lines)


# ------------------------------------------------------------------- reading
def read_legacy_file(path: str | Path, event_types: tuple[str, ...]) -> LegacyFile:
    """Read the labels of an old ``.mat`` label file, as they are."""
    path = Path(path)
    if not path.is_file():
        raise DataError(f"Label file not found: {path}")
    names = matfile.variable_names(path)
    name = next((candidate for candidate in _VARIABLES if candidate in names), None)
    if name is None:
        listing = ", ".join(names) if names else "nothing"
        raise DataError(
            f"{path.name} is not a label file of the MATLAB GUI: it has no variable "
            f"'data' or 'tempData' (it has: {listing})."
        )
    content = matfile.unwrap(matfile.load_variable(path, name))
    if not hasattr(content, "_fieldnames"):
        raise DataError(f"{path.name}: the variable '{name}' is not a struct.")

    list_types = {kind.lower() + _LIST_SUFFIX: kind for kind in event_types}
    other_lists = tuple(
        field
        for field in content._fieldnames
        if field.endswith(_LIST_SUFFIX)
        and field != _NOT_A_LABEL_LIST
        and field not in list_types
        and matfile.structs(getattr(content, field))
    )

    stored_events = matfile.structs(getattr(content, "events", None))
    if "events" in content._fieldnames:  # V12: one list, in the order labelled
        labels = [
            _legacy_label(item, matfile.text(getattr(item, "Type", None)) or "", f"label #{k}")
            for k, item in enumerate(stored_events, start=1)
        ]
        other_lists = ()  # the per-type lists of a V12 file repeat `events`
    else:
        labels = [
            _legacy_label(item, kind, f"{kind} #{k}")
            for field, kind in list_types.items()
            for k, item in enumerate(matfile.structs(getattr(content, field, None)), start=1)
        ]

    time_axis = getattr(content, "t_Vector", None)
    if not (isinstance(time_axis, np.ndarray) and time_axis.dtype.kind == "f" and time_axis.size):
        time_axis = None
    step = _whole(content, "winStep")
    current = _whole(content, "CurrInd")
    per_window = _whole(content, "samplePerwind")
    is_v12 = "events" in content._fieldnames
    return LegacyFile(
        path=path,
        version="V12" if is_v12 else "V11",
        labels=tuple(labels),
        in_label_order=is_v12,
        time_axis=None if time_axis is None else time_axis.astype(float).ravel(),
        n_samples=_whole(content, "NumSamples"),
        subject_id=matfile.text(getattr(content, "SubjectID", None)),
        window_layout=(per_window, step) if is_v12 and per_window and step else None,
        start_sample=(current - 1) * step if is_v12 and current and step else None,
        other_lists=other_lists,
    )


def _legacy_label(item: object, kind: str, origin: str) -> LegacyLabel:
    samples = matfile.whole_numbers(getattr(item, "TimeInds", None), 2)
    axis = matfile.whole_numbers(getattr(item, "SelectedAxNum", None), 1)
    times = matfile.numbers(getattr(item, "Time", None), 2)
    window = matfile.whole_numbers(getattr(item, "Window", None), 1)
    labelled_at = matfile.text(getattr(item, "LabelTime", None))
    return LegacyLabel(
        type=kind,
        origin=origin,
        samples=None if samples is None else (samples[0], samples[1]),
        axis=None if axis is None else axis[0],
        times=None if times is None else (times[0], times[1]),
        window=None if window is None else window[0],
        labelled_at=None if labelled_at is None else labelled_at.replace(" ", "T"),
    )


def _whole(content: object, field: str) -> int | None:
    found = matfile.whole_numbers(getattr(content, field, None), 1)
    return None if found is None else found[0]


# ------------------------------------------------------------------ checking
def plan_import(legacy: LegacyFile, recording: Recording) -> ImportReport:
    """Check every old label against the recording and decide what to keep."""
    _check_same_recording(legacy, recording)
    t = recording.t
    n = recording.n_samples

    kept: dict[tuple[int, int], Label] = {}
    skipped: list[str] = []
    conflicts: list[str] = []
    duplicates = reordered = 0
    for old in legacy.labels:
        if not old.type:
            skipped.append(f"{old.origin} has no event type")
            continue
        if old.samples is None:
            skipped.append(f"{old.origin} has no usable sample numbers")
            continue
        if old.axis is None or not 1 <= old.axis <= len(AXIS_NAMES):
            skipped.append(f"{old.origin} does not say which plot it was selected on")
            continue
        first, last = old.samples[0] - 1, old.samples[1] - 1  # MATLAB counts from 1
        times = old.times
        if first > last:
            first, last = last, first
            times = None if times is None else (times[1], times[0])
        if first < 0 or last >= n:
            skipped.append(
                f"{old.origin} is outside this recording (samples {first + 1} to {last + 1} of {n})"
            )
            continue
        if first == last:
            skipped.append(f"{old.origin} starts and ends on the same sample ({t[first]:.3f} s)")
            continue
        if legacy.time_axis is None and times is not None and not _times_fit(t, first, last, times):
            skipped.append(
                f"{old.origin} does not fit this recording: it was made at "
                f"{times[0]:.3f} to {times[1]:.3f} s, its samples are now at "
                f"{t[first]:.3f} to {t[last]:.3f} s"
            )
            continue
        if old.samples[0] > old.samples[1]:
            reordered += 1

        earlier = kept.get((first, last))
        if earlier is None:
            kept[(first, last)] = Label(
                type=old.type,
                start_index=first,
                end_index=last,
                axis=old.axis - 1,
                window=old.window,
                labelled_at=old.labelled_at,
            )
        elif earlier.type == old.type:
            duplicates += 1
        else:
            conflicts.append(
                f"{t[first]:.3f} to {t[last]:.3f} s is both {earlier.type} and {old.type}: "
                f"kept {earlier.type}"
            )

    labels = list(kept.values())
    if not legacy.in_label_order:  # per-type lists lost the order: use time order
        labels.sort(key=lambda label: (label.start_index, label.end_index))
    start_sample = legacy.start_sample
    if start_sample is None and labels:  # continue where the labels end
        start_sample = max(labels, key=lambda label: label.end_index).start_index
    return ImportReport(
        source=legacy.path,
        version=legacy.version,
        found=len(legacy.labels),
        labels=tuple(labels),
        duplicates=duplicates,
        reordered=reordered,
        conflicts=tuple(conflicts),
        skipped=tuple(skipped),
        other_lists=legacy.other_lists,
        start_sample=start_sample,
    )


def _check_same_recording(legacy: LegacyFile, recording: Recording) -> None:
    name = legacy.path.name
    if legacy.subject_id is not None and legacy.subject_id != recording.subject_id:
        raise DataError(
            f"Not imported: {name} is subject {legacy.subject_id}, "
            f"this recording is {recording.subject_id}."
        )
    if legacy.n_samples is not None and legacy.n_samples != recording.n_samples:
        raise DataError(
            f"Not imported: {name} has {legacy.n_samples} samples, this recording "
            f"{recording.n_samples} (different trials?)."
        )
    if legacy.time_axis is None:
        return
    # V11 left out one trial more than V12, so its recording may be shorter:
    # the part both have must be identical
    shared = min(legacy.time_axis.size, recording.n_samples)
    apart = np.abs(legacy.time_axis[:shared] - recording.t[:shared]) > _TIME_TOLERANCE_S
    if np.any(apart):
        k = int(np.argmax(apart))
        raise DataError(
            f"Not imported: {name} was labelled on another recording. Its time axis "
            f"differs from this one from sample {k + 1} on ({legacy.time_axis[k]:.4f} s "
            f"there, {recording.t[k]:.4f} s here). Check the subject and the recording "
            "file in the settings."
        )


def _times_fit(t: np.ndarray, first: int, last: int, times: tuple[float, float]) -> bool:
    """True if each sample is (one of) the nearest to the time stored with it.

    V11 stored the time of the mouse click and the nearest sample; V12 stored
    the time of the sample itself. Both pass on the recording they were made on.
    """
    for index, moment in ((first, times[0]), (last, times[1])):
        nearest = float(np.min(np.abs(t - moment)))
        if abs(float(t[index]) - moment) > nearest + _TIME_TOLERANCE_S:
            return False
    return True


# ----------------------------------------------------------------- importing
def import_legacy_labels(path: str | Path, session: Session, store: SessionStore) -> ImportReport:
    """Read an old label file into ``session`` and save it as a session file.

    The labels of ``session`` are replaced. Nothing is written when the file
    holds no usable label.
    """
    legacy = read_legacy_file(path, session.settings.event_types)
    report = plan_import(legacy, session.recording)
    if not report.labels:
        return report
    layout = (session.layout.samples_per_window, session.layout.step)
    keep_windows = legacy.window_layout == layout
    session.restore(report.labels, start_sample=report.start_sample, keep_windows=keep_windows)
    report = replace(report, session_file=store.save(session))
    log.info("Imported %d labels from %s", len(report.labels), legacy.path.name)
    return report
