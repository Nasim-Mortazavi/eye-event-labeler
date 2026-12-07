"""The made-up tables behind the Power BI dashboard (tools/make_demo_data.py)."""

from __future__ import annotations

import csv
import importlib.util
import sys
from pathlib import Path

import pytest

from eyelabel.export import ENCODING, EVENT_COLUMNS, EVENTS_FILE, RECORDING_COLUMNS, RECORDINGS_FILE

PROJECT_DIR = Path(__file__).parent.parent
SCRIPT = PROJECT_DIR / "tools" / "make_demo_data.py"
SAMPLE_DIR = PROJECT_DIR / "powerbi" / "sample-data"


def read_rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(encoding=ENCODING, newline="") as file:
        reader = csv.DictReader(file)
        return list(reader.fieldnames or []), list(reader)


@pytest.fixture(scope="module")
def demo_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    spec = importlib.util.spec_from_file_location("make_demo_data", SCRIPT)
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up here
    try:
        spec.loader.exec_module(module)
    finally:
        del sys.modules[spec.name]
    out = tmp_path_factory.mktemp("demo")
    assert module.main(["make_demo_data.py", str(out)]) == 0
    return out


def test_tables_have_the_export_columns(demo_dir: Path) -> None:
    columns, recordings = read_rows(demo_dir / RECORDINGS_FILE)
    assert tuple(columns) == RECORDING_COLUMNS
    columns, events = read_rows(demo_dir / EVENTS_FILE)
    assert tuple(columns) == EVENT_COLUMNS
    assert len(recordings) == 12
    assert {row["recording_id"] for row in events} <= {row["recording_id"] for row in recordings}


def test_every_review_status_occurs(demo_dir: Path) -> None:
    _, recordings = read_rows(demo_dir / RECORDINGS_FILE)
    by_status = {row["review_status"]: int(row["event_count"]) for row in recordings}
    assert set(by_status) == {"Reviewed", "In progress", "Not started"}
    assert by_status["Not started"] == 0


def test_saccades_follow_the_main_sequence(demo_dir: Path) -> None:
    _, events = read_rows(demo_dir / EVENTS_FILE)
    saccades = [
        (float(row["amplitude_2d_deg"]), float(row["peak_speed_2d_deg_s"]))
        for row in events
        if row["event_type"] == "Saccade" and row["peak_speed_2d_deg_s"]
    ]
    small = [speed for amplitude, speed in saccades if amplitude < 3]
    large = [speed for amplitude, speed in saccades if amplitude > 10]
    assert small
    assert large
    assert sum(large) / len(large) > 2 * sum(small) / len(small)


@pytest.mark.parametrize("name", [RECORDINGS_FILE, EVENTS_FILE])
def test_committed_sample_tables_are_current(demo_dir: Path, name: str) -> None:
    assert (SAMPLE_DIR / name).read_bytes() == (demo_dir / name).read_bytes(), (
        f"powerbi/sample-data/{name} is out of date: "
        "run `uv run python tools/make_demo_data.py powerbi/sample-data`"
    )
