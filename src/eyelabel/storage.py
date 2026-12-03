"""Session files: the autosave of the labels.

Python counterpart of ``saveSession_v12.m`` and ``loadButton_Callback_v12.m``.
One small file per launch, rewritten after every label change:

    <results root>/<subject id>/tmpResults/Session_<launch time>.json

It holds the labels with their numbers, the window on screen, the review
status, the settings used and a few facts about the recording (length, valid
time). Not the recording itself, so it stays small, and the reporting tables
can be built from session files alone.

In the file, sample indices count from 0 and ``end_index`` is the last sample
of an event; ``window`` and ``current_window`` count from 1. A number that
could not be measured is written as ``null``.
"""

from __future__ import annotations

import json
import logging
import math
import os
import time
from dataclasses import asdict, dataclass, fields
from datetime import datetime
from pathlib import Path
from typing import Any

from eyelabel import __version__
from eyelabel.errors import DataError, SessionError
from eyelabel.events import Event, Label
from eyelabel.recording import Recording
from eyelabel.session import Outcome, ReviewStatus, Session
from eyelabel.settings import Settings

log = logging.getLogger(__name__)

SESSION_FORMAT = "eyelabel-session"
FORMAT_VERSION = 1
FILE_PREFIX = "Session_"
FILE_SUFFIX = ".json"

_REPLACE_ATTEMPTS = 5  # a sync client (Google Drive, OneDrive) may hold the file briefly
_REPLACE_WAIT_S = 0.1
_EVENT_FIELDS = {item.name: item.type for item in fields(Event)}


@dataclass(frozen=True)
class RecordingInfo:
    """The facts about a recording that are kept with its labels."""

    subject_id: str
    eye: str
    source: str | None  #: file name of the recording
    n_samples: int
    sampling_rate: float  #: Hz
    duration: float  #: seconds, first to last sample
    valid_duration: float  #: seconds with a valid gaze position
    used_trials: tuple[int, ...]

    @classmethod
    def of(cls, recording: Recording) -> RecordingInfo:
        return cls(
            subject_id=recording.subject_id,
            eye=recording.eye,
            source=None if recording.source is None else recording.source.name,
            n_samples=recording.n_samples,
            sampling_rate=recording.sampling_rate,
            duration=recording.duration,
            valid_duration=recording.valid_duration,
            used_trials=recording.used_trials,
        )


@dataclass(frozen=True)
class SavedSession:
    """The contents of one session file."""

    path: Path
    saved_at: str  #: local time, ISO 8601
    app_version: str
    recording: RecordingInfo
    review_status: ReviewStatus
    samples_per_window: int
    step: int
    window_count: int
    current_window: int  #: counted from 1
    events: tuple[Event, ...]
    settings: dict[str, Any]

    @property
    def subject_id(self) -> str:
        return self.recording.subject_id

    @property
    def labels(self) -> tuple[Label, ...]:
        return tuple(event.label for event in self.events)

    @property
    def start_sample(self) -> int:
        """First sample of the window that was on screen."""
        return (self.current_window - 1) * self.step


# ------------------------------------------------------------------- writing
def session_document(session: Session, saved_at: datetime | None = None) -> dict[str, Any]:
    """Everything a session file holds, as plain JSON-ready values."""
    saved_at = saved_at or datetime.now()
    layout = session.layout
    document = {
        "format": SESSION_FORMAT,
        "format_version": FORMAT_VERSION,
        "app_version": __version__,
        "saved_at": saved_at.isoformat(timespec="seconds"),
        "indexing": (
            "start_index and end_index count samples from 0, end_index is the last "
            "sample of the event; window and current_window count from 1"
        ),
        "review_status": str(session.review_status),
        "recording": asdict(RecordingInfo.of(session.recording)),
        "windows": {
            "samples_per_window": layout.samples_per_window,
            "step": layout.step,
            "count": layout.count,
            "current_window": session.window_number,
        },
        "settings": session.settings.to_dict(),
        "measurements": asdict(session.kinematics.measurements),
        "events": [event.to_dict() for event in session.events],
    }
    return _without_nan(document)


def write_session(path: Path, session: Session, saved_at: datetime | None = None) -> None:
    """Write a session file. A crash cannot leave half a file behind."""
    text = json.dumps(session_document(session, saved_at), indent=2, allow_nan=False)
    try:
        write_text_safely(path, text + "\n")
    except OSError as exc:
        raise SessionError(f"AUTOSAVE FAILED: {path.name} could not be written ({exc}).") from exc


def write_text_safely(path: Path, text: str, encoding: str = "utf-8") -> None:
    """Write next to the target, then swap: a crash cannot leave half a file behind."""
    temporary = path.with_name(path.name + ".tmp")
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(temporary, "w", encoding=encoding, newline="") as file:
        file.write(text)
    _replace(temporary, path)


def _replace(temporary: Path, path: Path) -> None:
    for attempt in range(_REPLACE_ATTEMPTS):
        try:
            os.replace(temporary, path)
            return
        except PermissionError:
            if attempt == _REPLACE_ATTEMPTS - 1:
                raise
            time.sleep(_REPLACE_WAIT_S)


def _without_nan(value: Any) -> Any:
    """JSON has no NaN: a number that could not be measured becomes null."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {key: _without_nan(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_without_nan(item) for item in value]
    return value


# ------------------------------------------------------------------- reading
def read_session(path: str | Path) -> SavedSession:
    """Read a session file written by :func:`write_session`."""
    path = Path(path)
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise SessionError(f"Session file not found: {path}") from None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SessionError(f"{path.name} cannot be read as a session file: {exc}") from exc

    if not isinstance(document, dict) or document.get("format") != SESSION_FORMAT:
        raise SessionError(f"{path.name} is not an eyelabel session file.")
    version = document.get("format_version")
    if not isinstance(version, int) or version < 1:
        raise SessionError(f"{path.name} is damaged: it has no format version.")
    if version > FORMAT_VERSION:
        raise SessionError(
            f"{path.name} was written by a newer version of eyelabel "
            f"({document.get('app_version', '?')}). Update eyelabel to read it."
        )

    try:
        recording = document["recording"]
        windows = document["windows"]
        return SavedSession(
            path=path,
            saved_at=str(document["saved_at"]),
            app_version=str(document.get("app_version", "")),
            recording=RecordingInfo(
                subject_id=str(recording["subject_id"]),
                eye=str(recording["eye"]),
                source=None if recording.get("source") is None else str(recording["source"]),
                n_samples=int(recording["n_samples"]),
                sampling_rate=float(recording["sampling_rate"]),
                duration=float(recording["duration"]),
                valid_duration=float(recording["valid_duration"]),
                used_trials=tuple(int(trial) for trial in recording["used_trials"]),
            ),
            review_status=ReviewStatus(document["review_status"]),
            samples_per_window=int(windows["samples_per_window"]),
            step=int(windows["step"]),
            window_count=int(windows["count"]),
            current_window=int(windows["current_window"]),
            events=tuple(_event_from_dict(item) for item in document["events"]),
            settings=dict(document.get("settings", {})),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise SessionError(f"{path.name} is damaged: {_describe(exc)}.") from exc


def _event_from_dict(item: dict[str, Any]) -> Event:
    values: dict[str, Any] = {}
    for name, kind in _EVENT_FIELDS.items():
        value = item[name]
        if kind == "float":
            value = math.nan if value is None else float(value)
        elif kind == "int":
            value = int(value)
        elif kind == "str":
            if not isinstance(value, str):
                raise ValueError(f"'{name}' of an event must be text, not {value!r}")
        elif value is not None:  # "str | None"
            value = str(value)
        values[name] = value
    return Event(**values)


def _describe(exc: Exception) -> str:
    if isinstance(exc, KeyError):
        return f"'{exc.args[0]}' is missing"
    return str(exc) or type(exc).__name__


def list_session_files(directory: Path) -> list[Path]:
    """Session files of a folder, oldest first (the name carries the launch time)."""
    if not directory.is_dir():
        return []
    return sorted(directory.glob(f"{FILE_PREFIX}*{FILE_SUFFIX}"), key=lambda path: path.name)


# ----------------------------------------------------------------- restoring
def check_matches(saved: SavedSession, recording: Recording) -> None:
    """Refuse labels that belong to another recording."""
    name = saved.path.name
    if saved.subject_id != recording.subject_id:
        raise DataError(
            f"Not loaded: {name} is subject {saved.subject_id}, "
            f"this recording is {recording.subject_id}."
        )
    if saved.recording.n_samples != recording.n_samples:
        raise DataError(
            f"Not loaded: {name} has {saved.recording.n_samples} samples, this recording "
            f"{recording.n_samples} (different trials?)."
        )
    if saved.recording.eye != recording.eye:
        raise DataError(
            f"Not loaded: {name} was labelled on the {saved.recording.eye} eye, "
            f"this is the {recording.eye} eye."
        )


def restore_session(session: Session, saved: SavedSession) -> Outcome:
    """Continue from a saved session: its labels, its window, its review status.

    Only the labels are taken. Their numbers are measured again from the
    recording in ``session``, so they always match the current settings.
    """
    check_matches(saved, session.recording)
    same_windows = (saved.samples_per_window, saved.step) == (
        session.layout.samples_per_window,
        session.layout.step,
    )
    session.restore(
        saved.labels,
        start_sample=saved.start_sample,
        reviewed=saved.review_status is ReviewStatus.REVIEWED,
        keep_windows=same_windows,
    )
    return Outcome(f"Loaded {len(saved.events)} label(s) from {saved.path.name}.", changed=True)


# --------------------------------------------------------------------- store
class SessionStore:
    """The session files of one subject, and the file of this launch."""

    def __init__(self, directory: Path, started: datetime | None = None) -> None:
        self.directory = Path(directory)
        self.path = self._new_path(started or datetime.now())

    @classmethod
    def for_settings(cls, settings: Settings, started: datetime | None = None) -> SessionStore:
        return cls(settings.session_dir, started)

    def save(self, session: Session, saved_at: datetime | None = None) -> Path:
        """Write this launch's file. Raises :class:`SessionError` if it cannot."""
        write_session(self.path, session, saved_at)
        log.info("Session saved: %s (%d labels)", self.path.name, len(session.events))
        return self.path

    def earlier_files(self) -> list[Path]:
        """Session files of earlier launches, oldest first."""
        return [path for path in list_session_files(self.directory) if path != self.path]

    def latest_earlier(self) -> Path | None:
        """The file to continue from, or None when there is no earlier session."""
        earlier = self.earlier_files()
        return earlier[-1] if earlier else None

    def _new_path(self, started: datetime) -> Path:
        stem = f"{FILE_PREFIX}{started:%Y-%m-%d_%H-%M-%S}"
        path = self.directory / f"{stem}{FILE_SUFFIX}"
        counter = 2
        while path.exists():  # two launches within the same second
            path = self.directory / f"{stem}_{counter}{FILE_SUFFIX}"
            counter += 1
        return path
