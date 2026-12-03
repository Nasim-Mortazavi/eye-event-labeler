"""The reporting tables: one row per recording, one row per labelled event.

Made for a dashboard over all recordings of a results folder:

    <results root>/recordings.csv    one row per recording
    <results root>/events.csv        one row per event

The two are linked by ``recording_id``. They are built from the session files
alone, so the recordings themselves are not needed. For each recording the
newest session file counts: the file "Continue last session" would load.

The files are comma-separated, UTF-8 with a byte order mark (so Excel and
Power BI pick the right encoding), with a point as decimal sign. A number that
could not be measured is an empty cell.
"""

from __future__ import annotations

import csv
import io
import math
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from eyelabel.errors import ExportError, SessionError
from eyelabel.settings import SESSION_FOLDER
from eyelabel.storage import (
    RecordingInfo,
    SavedSession,
    list_session_files,
    read_session,
    write_text_safely,
)

RECORDINGS_FILE = "recordings.csv"
EVENTS_FILE = "events.csv"
ENCODING = "utf-8-sig"
DECIMALS = 6  # of every number in the tables; the session files keep full precision

#: Name of the plot an event was selected on, by axis number.
PLOT_NAMES: tuple[str, ...] = ("x", "y", "pupil")

RECORDING_COLUMNS: tuple[str, ...] = (
    "recording_id",
    "subject_id",
    "eye",
    "recording_file",
    "sampling_rate_hz",
    "trial_count",
    "duration_s",
    "valid_duration_s",
    "valid_duration_min",
    "event_count",
    "review_status",
    "session_file",
    "saved_at",
    "app_version",
)

EVENT_COLUMNS: tuple[str, ...] = (
    "recording_id",
    "event_number",
    "event_type",
    "plot",
    "start_time_s",
    "end_time_s",
    "duration_ms",
    "amplitude_2d_deg",
    "amplitude_x_deg",
    "amplitude_y_deg",
    "amplitude_on_plot",
    "mean_velocity_on_plot",
    "peak_speed_2d_deg_s",
    "peak_speed_on_axis_deg_s",
    "peak_acceleration_2d_deg_s2",
    "peak_acceleration_on_axis_deg_s2",
    "start_index",
    "end_index",
    "window",
    "labelled_at",
)

Row = dict[str, object]


def recording_id(info: RecordingInfo) -> str:
    """What links an event to its recording: subject and eye, e.g. ``Sub02_left``."""
    return f"{info.subject_id}_{info.eye}"


# ----------------------------------------------------------------------- rows
def recording_row(saved: SavedSession) -> Row:
    """The row of one recording, from its session file."""
    info = saved.recording
    return {
        "recording_id": recording_id(info),
        "subject_id": info.subject_id,
        "eye": info.eye,
        "recording_file": info.source,
        "sampling_rate_hz": info.sampling_rate,
        "trial_count": len(info.used_trials),
        "duration_s": info.duration,
        "valid_duration_s": info.valid_duration,
        "valid_duration_min": info.valid_duration / 60,
        "event_count": len(saved.events),
        "review_status": str(saved.review_status),
        "session_file": saved.path.name,
        "saved_at": saved.saved_at,
        "app_version": saved.app_version,
    }


def event_rows(saved: SavedSession) -> list[Row]:
    """One row per event of a session, in the order they were labelled."""
    key = recording_id(saved.recording)
    return [
        {
            "recording_id": key,
            "event_number": number,
            "event_type": event.type,
            "plot": PLOT_NAMES[event.axis],
            "start_time_s": event.start_time,
            "end_time_s": event.end_time,
            "duration_ms": event.duration * 1000,
            "amplitude_2d_deg": event.amp_2d,
            "amplitude_x_deg": event.amp_x,
            "amplitude_y_deg": event.amp_y,
            "amplitude_on_plot": event.delta,
            "mean_velocity_on_plot": event.mean_velocity,
            "peak_speed_2d_deg_s": event.max_speed,
            "peak_speed_on_axis_deg_s": event.max_speed_axis,
            "peak_acceleration_2d_deg_s2": event.max_acceleration,
            "peak_acceleration_on_axis_deg_s2": event.max_acceleration_axis,
            "start_index": event.start_index,
            "end_index": event.end_index,
            "window": event.window,
            "labelled_at": event.labelled_at,
        }
        for number, event in enumerate(saved.events, start=1)
    ]


@dataclass(frozen=True)
class Tables:
    recordings: tuple[Row, ...]
    events: tuple[Row, ...]


def build_tables(sessions: Iterable[SavedSession]) -> Tables:
    """The two tables for these sessions (one session per recording)."""
    sessions = list(sessions)
    keys = [recording_id(saved.recording) for saved in sessions]
    repeated = sorted({key for key in keys if keys.count(key) > 1})
    if repeated:
        raise ExportError(f"More than one session for {', '.join(repeated)}.")
    return Tables(
        recordings=tuple(recording_row(saved) for saved in sessions),
        events=tuple(row for saved in sessions for row in event_rows(saved)),
    )


# ----------------------------------------------------- finding the session files
def latest_sessions(results_root: Path) -> tuple[list[SavedSession], list[str]]:
    """The newest readable session of every recording under ``results_root``.

    Returns the sessions, ordered by recording id, and a note for every file
    that was left out (damaged, or an older copy of a recording in another folder).
    """
    results_root = Path(results_root)
    newest: dict[str, SavedSession] = {}
    notes: list[str] = []
    if not results_root.is_dir():
        return [], notes
    for subject_dir in sorted(path for path in results_root.iterdir() if path.is_dir()):
        in_this_folder: set[str] = set()
        for path in reversed(list_session_files(subject_dir / SESSION_FOLDER)):  # newest first
            try:
                saved = read_session(path)
            except SessionError as exc:
                notes.append(f"{subject_dir.name}: {exc}")
                continue
            key = recording_id(saved.recording)
            if key in in_this_folder:
                continue  # an earlier launch on the same recording
            in_this_folder.add(key)
            other = newest.get(key)
            if other is None:
                newest[key] = saved
                continue
            older, newer = sorted((other, saved), key=lambda item: item.saved_at)
            newest[key] = newer
            notes.append(
                f"{key} has sessions in two folders; the older one is left out "
                f"({older.path.parent.parent.name}/{older.path.name})."
            )
    return [newest[key] for key in sorted(newest)], notes


# -------------------------------------------------------------------- writing
def table_text(rows: Iterable[Row], columns: tuple[str, ...]) -> str:
    """A table as comma-separated text, with a header line."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(columns)
    for row in rows:
        writer.writerow([_cell(row[name]) for name in columns])
    return buffer.getvalue()


def _cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return repr(round(value, DECIMALS)) if math.isfinite(value) else ""
    return str(value)


def write_tables(tables: Tables, folder: Path) -> tuple[Path, Path]:
    """Write ``recordings.csv`` and ``events.csv`` into ``folder``. Returns the two paths."""
    folder = Path(folder)
    written = []
    for name, rows, columns in (
        (RECORDINGS_FILE, tables.recordings, RECORDING_COLUMNS),
        (EVENTS_FILE, tables.events, EVENT_COLUMNS),
    ):
        path = folder / name
        try:
            write_text_safely(path, table_text(rows, columns), encoding=ENCODING)
        except OSError as exc:
            raise ExportError(
                f"{name} could not be written ({exc}). "
                "If it is open in Excel, close it there and export again."
            ) from exc
        written.append(path)
    return written[0], written[1]


@dataclass(frozen=True)
class ExportReport:
    """What an export did, for the person to read."""

    results_root: Path
    sessions: tuple[SavedSession, ...]
    notes: tuple[str, ...]
    recordings_file: Path | None = None
    events_file: Path | None = None

    @property
    def event_count(self) -> int:
        return sum(len(saved.events) for saved in self.sessions)

    @property
    def headline(self) -> str:
        if not self.sessions:
            return f"Nothing to export: no saved sessions in {self.results_root}."
        return (
            f"Exported {len(self.sessions)} recording(s) and {self.event_count} event(s) "
            f"to {self.recordings_file.parent}."
        )

    def summary(self, limit: int | None = None) -> str:
        """What was written and from which session files; at most ``limit`` recordings listed."""
        lines = [self.headline]
        if self.sessions:
            lines.append(f"  {RECORDINGS_FILE}   one row per recording")
            lines.append(f"  {EVENTS_FILE}       one row per event")
            lines.append("")
            width = max(len(recording_id(saved.recording)) for saved in self.sessions)
            listed = self.sessions if limit is None else self.sessions[:limit]
            for saved in listed:
                lines.append(
                    f"  {recording_id(saved.recording):<{width}}   "
                    f"{len(saved.events):>4} event(s)   {saved.review_status!s:<11}   "
                    f"{saved.path.name}"
                )
            if len(listed) < len(self.sessions):
                lines.append(f"  ... and {len(self.sessions) - len(listed)} more")
        if self.notes:
            lines.append("")
            lines.append("Left out:")
            lines.extend(f"  {note}" for note in self.notes)
        return "\n".join(lines)


def export_tables(results_root: Path, folder: Path | None = None) -> ExportReport:
    """Write the two tables for every recording under ``results_root``.

    They go into ``folder``, by default the results root itself. Nothing is
    written when there is no saved session.
    """
    results_root = Path(results_root)
    sessions, notes = latest_sessions(results_root)
    if not sessions:
        return ExportReport(results_root, (), tuple(notes))
    recordings_file, events_file = write_tables(build_tables(sessions), folder or results_root)
    return ExportReport(results_root, tuple(sessions), tuple(notes), recordings_file, events_file)
