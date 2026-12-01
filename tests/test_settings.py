from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pytest

from eyelabel.errors import SettingsError
from eyelabel.settings import Settings

from .conftest import PROJECT_DIR


def test_defaults_are_the_v12_values():
    s = Settings()
    assert (s.monitor_width_cm, s.monitor_height_cm, s.eye_monitor_distance_cm) == (54, 30, 58)
    assert s.degree_conversion == "atan"
    assert (s.sgolay_order, s.sgolay_window, s.gap_factor) == (2, 11, 1.5)
    assert (s.window_seconds, s.window_overlap_seconds) == (2.0, 0.0)
    assert s.event_types == ("Saccade", "Smooth", "Fixation", "OKN", "SaccSmooth", "Noise")
    assert (s.eye, s.drop_last_trials) == ("left", 1)


def test_example_file_loads():
    s = Settings.from_toml(PROJECT_DIR / "eyelabel.example.toml")
    assert s.subject_id == "Sub01_02"
    assert s.data_file == PROJECT_DIR / "CircleMaze_Sub01_02.mat"
    assert s.results_root == PROJECT_DIR / "Results"
    assert s.session_dir == PROJECT_DIR / "Results" / "Sub01_02" / "tmpResults"


def test_paths_are_relative_to_the_settings_file(tmp_path: Path):
    file = tmp_path / "cfg" / "eyelabel.toml"
    file.parent.mkdir()
    file.write_text('[subject]\nid = "S1"\ndata_file = "data/rec.mat"\n', encoding="utf-8")
    s = Settings.from_toml(file)
    assert s.data_file == tmp_path / "cfg" / "data" / "rec.mat"
    assert s.results_root == tmp_path / "cfg" / "Results"


def test_absolute_paths_are_kept(tmp_path: Path):
    file = tmp_path / "eyelabel.toml"
    target = (tmp_path / "elsewhere" / "out").as_posix()
    file.write_text(f'[results]\nroot = "{target}"\n', encoding="utf-8")
    assert Settings.from_toml(file).results_root == Path(target)


@pytest.mark.parametrize(
    ("text", "fragment"),
    [
        ("[subjects]\nid = 'S1'\n", "unknown section"),
        ("[subject]\nidd = 'S1'\n", "unknown key 'idd'"),
        ("[subject\n", "not valid TOML"),
        ("[subject]\ndata_file = 3\n", "must be text"),
    ],
)
def test_mistakes_in_the_file_are_named(tmp_path: Path, text: str, fragment: str):
    file = tmp_path / "eyelabel.toml"
    file.write_text(text, encoding="utf-8")
    with pytest.raises(SettingsError, match=fragment):
        Settings.from_toml(file)


def test_missing_file():
    with pytest.raises(SettingsError, match="not found"):
        Settings.from_toml("no_such_settings.toml")


@pytest.mark.parametrize(
    "changes",
    [
        {"subject_id": ""},
        {"subject_id": "a/b"},
        {"eye": "both"},
        {"degree_conversion": "tan"},
        {"drop_last_trials": -1},
        {"drop_last_trials": 1.5},
        {"monitor_width_cm": 0},
        {"eye_monitor_distance_cm": "58"},
        {"sgolay_window": 10},
        {"sgolay_order": 11},
        {"gap_factor": 1},
        {"window_seconds": 0},
        {"window_overlap_seconds": 2.0},
        {"window_overlap_seconds": True},
        {"event_types": ()},
        {"event_types": ("Saccade", "Saccade")},
        {"event_types": "Saccade"},
    ],
)
def test_bad_values_are_refused(changes: dict):
    with pytest.raises(SettingsError):
        Settings(**changes)


def test_settings_cannot_be_changed_in_place():
    s = Settings()
    with pytest.raises(dataclasses.FrozenInstanceError):
        s.eye = "right"  # type: ignore[misc]
    assert dataclasses.replace(s, eye="right").eye == "right"


def test_to_dict_is_json_ready():
    s = Settings(subject_id="S1", data_file="rec.mat", event_types=["Saccade", "Noise"])
    d = json.loads(json.dumps(s.to_dict()))
    assert d["subject_id"] == "S1"
    assert d["data_file"] == "rec.mat"
    assert d["event_types"] == ["Saccade", "Noise"]
    assert set(d) == {f.name for f in dataclasses.fields(Settings)}
