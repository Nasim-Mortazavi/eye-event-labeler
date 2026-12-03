from __future__ import annotations

from pathlib import Path

import pytest

from eyelabel import __version__
from eyelabel.cli import main

from .conftest import REFERENCE_FILE, V11_LABELS_FILE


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


def test_an_unknown_command_is_refused(capsys):
    # (no command at all opens the window: see test_gui_window.py)
    with pytest.raises(SystemExit) as stop:
        main(["no-such-command"])
    assert stop.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


# ------------------------------------------------------- sessions and importing
def test_importing_old_labels_and_listing_the_sessions(tmp_path, capsys):
    settings_file = write_settings(tmp_path, REFERENCE_FILE)
    assert main(["sessions", "--settings", str(settings_file)]) == 0
    assert "No saved sessions for Reference" in capsys.readouterr().out

    command = ["import-matlab", str(V11_LABELS_FILE), "--settings", str(settings_file)]
    assert main(command) == 0
    out = capsys.readouterr().out
    assert "8 of 11 label(s) imported from v11_labels_example.mat" in out
    (session_file,) = (tmp_path / "Results" / "Reference" / "tmpResults").glob("Session_*.json")
    assert str(session_file) in out

    broken = session_file.with_name("Session_2000-01-01_00-00-00.json")
    broken.write_text("{", encoding="utf-8")
    assert main(["sessions", "--settings", str(settings_file)]) == 0
    out = capsys.readouterr().out
    assert "Saved sessions of Reference" in out
    assert f"{session_file.name}  saved " in out
    assert "8 label(s)  In progress  window 5 of 7" in out
    assert f"{broken.name} cannot be read as a session file" in out


def test_importing_with_the_recording_named_on_the_command_line(tmp_path, capsys):
    settings_file = tmp_path / "eyelabel.toml"
    lines = ["[subject]", 'id = "Reference"', 'data_variable = "CM"', ""]
    settings_file.write_text("\n".join(lines), encoding="utf-8")
    command = ["import-matlab", str(V11_LABELS_FILE), str(REFERENCE_FILE)]
    assert main([*command, "--settings", str(settings_file)]) == 0
    assert "8 of 11" in capsys.readouterr().out


def test_importing_the_wrong_kind_of_file(tmp_path, capsys):
    settings_file = write_settings(tmp_path, REFERENCE_FILE)
    command = ["import-matlab", str(REFERENCE_FILE), "--settings", str(settings_file)]
    assert main(command) == 2  # a recording is not a label file
    err = capsys.readouterr().err
    assert "is not a label file of the MATLAB GUI" in err
    assert "Traceback" not in err
    assert not (tmp_path / "Results").exists()
