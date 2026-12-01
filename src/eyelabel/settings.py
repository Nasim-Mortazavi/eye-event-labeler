"""Settings of one labelling project: subject, screen geometry, filter, display.

Everything V12 kept in ``eyeConfig_v12.m`` lives here, with the same defaults.
The values are read from a TOML file, so labelling another subject never
means editing code.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

from eyelabel.errors import SettingsError

DEFAULT_EVENT_TYPES: tuple[str, ...] = (
    "Saccade",
    "Smooth",
    "Fixation",
    "OKN",
    "SaccSmooth",
    "Noise",
)
EYES: tuple[str, ...] = ("left", "right")
DEGREE_CONVERSIONS: tuple[str, ...] = ("atan", "linear")

#: Layout of the TOML file: section -> key -> name of the Settings field.
_TOML_KEYS: dict[str, dict[str, str]] = {
    "subject": {
        "id": "subject_id",
        "data_file": "data_file",
        "data_variable": "data_variable",
        "eye": "eye",
        "drop_last_trials": "drop_last_trials",
    },
    "screen": {
        "width_cm": "monitor_width_cm",
        "height_cm": "monitor_height_cm",
        "eye_distance_cm": "eye_monitor_distance_cm",
        "degree_conversion": "degree_conversion",
    },
    "filter": {
        "sgolay_order": "sgolay_order",
        "sgolay_window": "sgolay_window",
        "gap_factor": "gap_factor",
    },
    "display": {
        "window_seconds": "window_seconds",
        "window_overlap_seconds": "window_overlap_seconds",
    },
    "events": {"types": "event_types"},
    "results": {"root": "results_root"},
}
_PATH_FIELDS = ("data_file", "results_root")
_FORBIDDEN_IN_FOLDER_NAME = set('<>:"/\\|?*')


@dataclass(frozen=True)
class Settings:
    """All adjustable values. Instances are checked on creation and immutable."""

    # Subject and data source
    subject_id: str = "Subject"
    data_file: Path | None = None
    data_variable: str | None = None  # None: the only variable in the file
    eye: str = "left"
    drop_last_trials: int = 1

    # Screen geometry, the only place it is defined
    monitor_width_cm: float = 54.0
    monitor_height_cm: float = 30.0
    eye_monitor_distance_cm: float = 58.0
    degree_conversion: str = "atan"

    # Filtering
    sgolay_order: int = 2
    sgolay_window: int = 11
    gap_factor: float = 1.5

    # Display
    window_seconds: float = 2.0
    window_overlap_seconds: float = 0.0

    # Events
    event_types: tuple[str, ...] = DEFAULT_EVENT_TYPES

    # Where results go
    results_root: Path = Path("Results")

    def __post_init__(self) -> None:
        if self.data_file is not None:
            object.__setattr__(self, "data_file", Path(self.data_file))
        object.__setattr__(self, "results_root", Path(self.results_root))
        if isinstance(self.event_types, list):
            object.__setattr__(self, "event_types", tuple(self.event_types))
        self._validate()

    # ------------------------------------------------------------------ paths
    @property
    def session_dir(self) -> Path:
        """Folder of this subject's autosaves (same layout as V12)."""
        return self.results_root / self.subject_id / "tmpResults"

    @property
    def export_dir(self) -> Path:
        """Folder offered for the full export of this subject."""
        return self.results_root / self.subject_id

    # ------------------------------------------------------------- conversion
    @classmethod
    def from_toml(cls, path: str | Path) -> Settings:
        """Read a settings file. Relative paths are taken from its folder."""
        path = Path(path)
        try:
            with path.open("rb") as handle:
                document = tomllib.load(handle)
        except FileNotFoundError:
            raise SettingsError(f"Settings file not found: {path}") from None
        except tomllib.TOMLDecodeError as exc:
            raise SettingsError(f"{path.name} is not valid TOML: {exc}") from exc

        values: dict[str, Any] = {}
        for section, content in document.items():
            if section not in _TOML_KEYS:
                raise SettingsError(
                    f"{path.name}: unknown section [{section}]. "
                    f"Sections are: {', '.join(_TOML_KEYS)}."
                )
            if not isinstance(content, dict):
                raise SettingsError(f"{path.name}: [{section}] must be a section, not a value.")
            for key, value in content.items():
                if key not in _TOML_KEYS[section]:
                    raise SettingsError(
                        f"{path.name}: unknown key '{key}' in [{section}]. "
                        f"Keys are: {', '.join(_TOML_KEYS[section])}."
                    )
                values[_TOML_KEYS[section][key]] = value

        for name in _PATH_FIELDS:
            if values.get(name) is not None:
                if not isinstance(values[name], str):
                    raise SettingsError(f"{path.name}: '{name}' must be text (a path).")
                candidate = Path(values[name]).expanduser()
                values[name] = candidate if candidate.is_absolute() else path.parent / candidate
        if "results_root" not in values:
            values["results_root"] = path.parent / cls.results_root
        return cls(**values)

    def to_dict(self) -> dict[str, Any]:
        """Plain values, safe to write as JSON alongside the labels."""
        out: dict[str, Any] = {}
        for item in fields(self):
            value = getattr(self, item.name)
            if isinstance(value, Path):
                value = str(value)
            elif isinstance(value, tuple):
                value = list(value)
            out[item.name] = value
        return out

    # -------------------------------------------------------------- checking
    def _validate(self) -> None:
        if not isinstance(self.subject_id, str) or not self.subject_id.strip():
            raise SettingsError("The subject id must not be empty.")
        bad = sorted(_FORBIDDEN_IN_FOLDER_NAME.intersection(self.subject_id))
        if bad:
            raise SettingsError(
                f"The subject id '{self.subject_id}' is used as a folder name and "
                f"cannot contain: {' '.join(bad)}"
            )
        if self.data_variable is not None and not isinstance(self.data_variable, str):
            raise SettingsError("data_variable must be text.")
        if self.eye not in EYES:
            raise SettingsError(f"eye must be one of {EYES}, not {self.eye!r}.")
        if self.degree_conversion not in DEGREE_CONVERSIONS:
            raise SettingsError(
                f"degree_conversion must be one of {DEGREE_CONVERSIONS}, "
                f"not {self.degree_conversion!r}."
            )

        _whole("drop_last_trials", self.drop_last_trials, minimum=0)
        _positive("width_cm", self.monitor_width_cm)
        _positive("height_cm", self.monitor_height_cm)
        _positive("eye_distance_cm", self.eye_monitor_distance_cm)

        _whole("sgolay_order", self.sgolay_order, minimum=0)
        _whole("sgolay_window", self.sgolay_window, minimum=3)
        if self.sgolay_window % 2 == 0:
            raise SettingsError(f"sgolay_window must be odd, not {self.sgolay_window}.")
        if self.sgolay_order >= self.sgolay_window:
            raise SettingsError("sgolay_order must be smaller than sgolay_window.")
        _number("gap_factor", self.gap_factor)
        if self.gap_factor <= 1:
            raise SettingsError(f"gap_factor must be larger than 1, not {self.gap_factor}.")

        _positive("window_seconds", self.window_seconds)
        _number("window_overlap_seconds", self.window_overlap_seconds)
        if not 0 <= self.window_overlap_seconds < self.window_seconds:
            raise SettingsError(
                "window_overlap_seconds must be at least 0 and smaller than window_seconds."
            )

        types = self.event_types
        if (
            not isinstance(types, tuple)
            or not types
            or not all(isinstance(name, str) and name.strip() for name in types)
        ):
            raise SettingsError("events.types must be a list of names, for example ['Saccade'].")
        if len(set(types)) != len(types):
            raise SettingsError("events.types has the same name twice.")


def _number(name: str, value: object) -> None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise SettingsError(f"{name} must be a number, not {value!r}.")


def _positive(name: str, value: object) -> None:
    _number(name, value)
    if not value > 0:  # type: ignore[operator]
        raise SettingsError(f"{name} must be larger than 0, not {value!r}.")


def _whole(name: str, value: object, *, minimum: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise SettingsError(f"{name} must be a whole number, not {value!r}.")
    if value < minimum:
        raise SettingsError(f"{name} must be at least {minimum}, not {value}.")
