"""Read a Tobii gaze recording and join its trials into continuous vectors.

Python counterpart of ``eyeData_Input_v12.m``. A recording file is a MATLAB
``.mat`` holding one struct array with a trial per element; each trial has
``UserVars.Tobii_Gaze``, a matrix with one column per sample.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from scipy.io import loadmat, whosmat

from eyelabel.errors import DataError
from eyelabel.settings import Settings

log = logging.getLogger(__name__)

#: Rows of a ``Tobii_Gaze`` matrix (zero-based): x, y, pupil for each eye.
EYE_ROWS: dict[str, tuple[int, int, int]] = {"left": (0, 1, 2), "right": (4, 5, 6)}
#: Row holding the device time stamp, in microseconds.
TIME_ROW = 8
_MICROSECONDS_PER_SECOND = 1e6


@dataclass(frozen=True)
class Recording:
    """One subject's gaze, all trials joined. Arrays have one value per sample."""

    t: np.ndarray  #: seconds from the first sample
    x: np.ndarray  #: horizontal gaze, 0..1 of the screen, NaN when invalid
    y: np.ndarray  #: vertical gaze, 0..1 of the screen (0 = top), NaN when invalid
    pupil: np.ndarray  #: pupil size, NaN when invalid
    trial_id: np.ndarray  #: trial number of each sample, counted from 1
    used_trials: tuple[int, ...]
    sampling_rate: float  #: Hz
    subject_id: str
    eye: str
    source: Path | None = None

    @property
    def n_samples(self) -> int:
        return int(self.t.size)

    @property
    def duration(self) -> float:
        """Length of the recording in seconds."""
        return float(self.t[-1] - self.t[0])

    @property
    def valid_duration(self) -> float:
        """Seconds with a valid gaze position: the denominator for event rates."""
        valid = ~(np.isnan(self.x) | np.isnan(self.y))
        return float(np.count_nonzero(valid) / self.sampling_rate)

    @property
    def invalid_fraction(self) -> float:
        """Share of samples without a valid gaze position."""
        return float(np.mean(np.isnan(self.x) | np.isnan(self.y)))

    def summary(self) -> str:
        return (
            f"{self.subject_id}, {len(self.used_trials)} trials, {self.n_samples} samples, "
            f"{self.sampling_rate:.1f} Hz, {100 * self.invalid_fraction:.1f}% invalid gaze"
        )


def load_recording(settings: Settings) -> Recording:
    """Read the recording named in the settings."""
    if settings.data_file is None:
        raise DataError("No recording file is set (subject.data_file in the settings).")
    trials = read_gaze_trials(settings.data_file, settings.data_variable)
    return build_recording(trials, settings, source=settings.data_file)


def read_gaze_trials(path: str | Path, variable: str | None = None) -> list[np.ndarray | None]:
    """Return the ``Tobii_Gaze`` matrix of every trial in a ``.mat`` file.

    A trial without gaze data gives ``None``. ``variable`` names the struct
    array; it may be left out when the file holds a single variable.
    """
    path = Path(path)
    if not path.is_file():
        raise DataError(f"Recording file not found: {path}")
    names = [name for name, _shape, _kind in _read_mat(path, whosmat, str(path))]
    name = _choose_variable(names, variable, path)
    contents = _read_mat(
        path, loadmat, str(path), variable_names=[name], squeeze_me=False, struct_as_record=False
    )
    trials = np.atleast_1d(contents[name]).ravel()
    return [_trial_gaze(trial) for trial in trials]


def build_recording(
    trials: Sequence[object], settings: Settings, source: Path | None = None
) -> Recording:
    """Join per-trial gaze matrices into one :class:`Recording`.

    ``trials`` holds one matrix per trial (rows as in ``Tobii_Gaze``), or
    ``None`` for a trial without gaze. Negative gaze and non-positive pupil
    values mark invalid samples and become NaN.
    """
    rows = EYE_ROWS[settings.eye]
    n_trials = len(trials) - settings.drop_last_trials
    if n_trials < 1:
        raise DataError(
            f"No trials left: the file has {len(trials)} and the last "
            f"{settings.drop_last_trials} are dropped (subject.drop_last_trials)."
        )

    x_parts, y_parts, p_parts, t_parts, id_parts = [], [], [], [], []
    used: list[int] = []
    for number, trial in enumerate(trials[:n_trials], start=1):
        gaze = _as_gaze_matrix(trial)
        if gaze is None:
            continue  # trial without gaze data: skip it
        x_parts.append(gaze[rows[0]])
        y_parts.append(gaze[rows[1]])
        p_parts.append(gaze[rows[2]])
        t_parts.append(gaze[TIME_ROW])
        id_parts.append(np.full(gaze.shape[1], number, dtype=np.int32))
        used.append(number)

    if not used:
        raise DataError(f"No Tobii_Gaze samples found in the first {n_trials} trials.")

    x = np.concatenate(x_parts)
    y = np.concatenate(y_parts)
    pupil = np.concatenate(p_parts)
    t = np.concatenate(t_parts)

    x[x < 0] = np.nan
    y[y < 0] = np.nan
    pupil[pupil <= 0] = np.nan
    t = (t - t[0]) / _MICROSECONDS_PER_SECOND

    steps = np.diff(t)
    steps = steps[steps > 0]
    if steps.size == 0:
        raise DataError("The time stamps do not advance, so there is no sampling rate.")

    recording = Recording(
        t=t,
        x=x,
        y=y,
        pupil=pupil,
        trial_id=np.concatenate(id_parts),
        used_trials=tuple(used),
        sampling_rate=float(1.0 / np.median(steps)),  # whole recording, not one trial
        subject_id=settings.subject_id,
        eye=settings.eye,
        source=None if source is None else Path(source),
    )
    log.info("Recording loaded: %s", recording.summary())
    return recording


# --------------------------------------------------------------------- helpers
def _read_mat(path: Path, reader: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """Call a scipy reader and turn any failure into a message for the user."""
    try:
        return reader(*args, **kwargs)
    except NotImplementedError as exc:
        raise DataError(
            f"{path.name} was saved in MATLAB's v7.3 format, which is not supported. "
            "In MATLAB, save it again with: save(filename, variable, '-v7')"
        ) from exc
    except Exception as exc:  # scipy raises many different errors for a damaged file
        raise DataError(f"{path.name} cannot be read as a MATLAB file: {exc}") from exc


def _choose_variable(names: list[str], wanted: str | None, path: Path) -> str:
    if wanted is not None and wanted in names:
        return wanted
    if len(names) == 1:
        if wanted is not None:
            log.warning(
                'The file holds "%s", the settings ask for "%s". Using it; check that '
                "the subject id in the settings is the right one.",
                names[0],
                wanted,
            )
        return names[0]
    listing = ", ".join(names) if names else "nothing"
    if wanted is None:
        raise DataError(
            f"{path.name} holds several variables ({listing}). "
            "Name the one to use (subject.data_variable in the settings)."
        )
    raise DataError(f'Variable "{wanted}" is not in {path.name} (it has: {listing}).')


def _trial_gaze(trial: object) -> np.ndarray | None:
    """``trial.UserVars.Tobii_Gaze`` of one element of the struct array."""
    user_vars = _unwrap(getattr(trial, "UserVars", None))
    gaze = getattr(user_vars, "Tobii_Gaze", None)
    return _as_gaze_matrix(gaze)


def _unwrap(value: object) -> object:
    """A MATLAB scalar struct arrives as a 1x1 array: take the element."""
    if isinstance(value, np.ndarray):
        return value.flat[0] if value.size == 1 else None
    return value


def _as_gaze_matrix(value: object) -> np.ndarray | None:
    if value is None:
        return None
    try:
        gaze = np.array(value, dtype=float)  # a copy: the caller's data is not changed
    except (TypeError, ValueError):
        return None
    if gaze.ndim != 2 or gaze.shape[0] <= TIME_ROW or gaze.shape[1] == 0:
        return None
    return gaze
