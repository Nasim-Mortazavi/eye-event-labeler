from __future__ import annotations

from pathlib import Path

import pytest

from eyelabel import __version__
from eyelabel.cli import main

from .conftest import REFERENCE_FILE


def write_settings(folder: Path, data_file: Path) -> Path:
    file = folder / "eyelabel.toml"
    file.write_text(
        f'[subject]\nid = "Reference"\ndata_file = "{data_file.as_posix()}"\n'
        'data_variable = "CM"\n',
        encoding="utf-8",
    )
    return file


def test_version(capsys):
    with pytest.raises(SystemExit) as stop:
        main(["--version"])
    assert stop.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_info_summarises_a_recording(tmp_path, capsys):
    settings_file = write_settings(tmp_path, REFERENCE_FILE)
    assert main(["info", "--settings", str(settings_file)]) == 0
    out = capsys.readouterr().out
    assert "Reference, 5 trials, 3270 samples, 250.0 Hz" in out
    assert "54 x 30 cm at 58 cm" in out
    assert "order 2, 11 samples" in out


def test_problems_are_reported_in_plain_words(tmp_path, capsys):
    settings_file = write_settings(tmp_path, tmp_path / "missing.mat")
    assert main(["info", "--settings", str(settings_file)]) == 2
    err = capsys.readouterr().err
    assert "Recording file not found" in err
    assert "Traceback" not in err


def test_a_command_is_required(capsys):
    with pytest.raises(SystemExit) as stop:
        main([])
    assert stop.value.code == 2
