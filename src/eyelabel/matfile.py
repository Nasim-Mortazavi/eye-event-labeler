"""Reading MATLAB ``.mat`` files, with every failure turned into a plain message."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
from scipy.io import loadmat, whosmat

from eyelabel.errors import DataError


def variable_names(path: Path) -> list[str]:
    """Names of the variables saved in a file (MATLAB's own bookkeeping left out)."""
    listing = _read(path, whosmat, str(path))
    return [name for name, _shape, _kind in listing if not name.startswith("__")]


def load_variable(path: Path, name: str) -> Any:
    """One variable of a file. Structs arrive as objects with attributes."""
    contents = _read(
        path, loadmat, str(path), variable_names=[name], squeeze_me=False, struct_as_record=False
    )
    return contents[name]


def unwrap(value: object) -> object:
    """A MATLAB scalar struct arrives as a 1x1 array: take the element."""
    if isinstance(value, np.ndarray):
        return value.flat[0] if value.size == 1 else None
    return value


def structs(value: object) -> list[Any]:
    """Every struct inside a struct array or a (nested) cell array, in order."""
    if hasattr(value, "_fieldnames"):
        return [value]
    if isinstance(value, np.ndarray) and value.dtype == object:
        found: list[Any] = []
        for item in value.ravel():
            found.extend(structs(item))
        return found
    return []


def numbers(value: object, count: int) -> tuple[float, ...] | None:
    """``count`` finite numbers stored in a field, or None if it holds anything else."""
    if not isinstance(value, np.ndarray) or value.dtype.kind not in "iuf" or value.size != count:
        return None
    flat = value.astype(float).ravel()
    return tuple(float(item) for item in flat) if np.all(np.isfinite(flat)) else None


def whole_numbers(value: object, count: int) -> tuple[int, ...] | None:
    """``count`` whole numbers stored in a field, or None if it holds anything else."""
    found = numbers(value, count)
    if found is None or any(item != int(item) for item in found):
        return None
    return tuple(int(item) for item in found)


def text(value: object) -> str | None:
    """A char vector stored in a field, or None (MATLAB string objects cannot be read)."""
    if isinstance(value, np.ndarray) and value.dtype.kind == "U" and value.size >= 1:
        return str(value.ravel()[0])
    return value if isinstance(value, str) else None


def _read(path: Path, reader: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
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
