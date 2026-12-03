"""``eyelabel-gui``: the window without a console window."""

from __future__ import annotations

import subprocess
import sys

import pytest

from eyelabel.gui import windowed

on_windows = pytest.mark.skipif(sys.platform != "win32", reason="consoles open only on Windows")


@pytest.fixture
def opened_here(monkeypatch) -> list[list[str]]:
    """The arguments of every window opened in this process (none is really opened)."""
    from eyelabel.gui import app

    calls: list[list[str]] = []

    def open_window(arguments):
        calls.append(list(arguments))
        return 7

    monkeypatch.setattr(app, "main", open_window)
    return calls


@pytest.fixture
def started(monkeypatch) -> list[tuple[list[str], dict]]:
    """The command and options of every process started (none is really started)."""
    calls: list[tuple[list[str], dict]] = []
    monkeypatch.setattr(
        subprocess, "Popen", lambda command, **options: calls.append((command, options))
    )
    return calls


def test_without_a_console_the_window_opens_in_this_process(monkeypatch, opened_here, started):
    monkeypatch.setattr(windowed, "has_console", lambda: False)
    assert windowed.main(["recording.mat", "--settings", "eyelabel.toml"]) == 7
    assert opened_here == [["recording.mat", "--settings", "eyelabel.toml"]]
    assert started == []


@on_windows
def test_with_a_console_the_window_starts_as_a_process_without_one(
    monkeypatch, opened_here, started
):
    monkeypatch.setattr(windowed, "has_console", lambda: True)

    assert windowed.main(["recording.mat"]) == 0

    assert opened_here == []
    [(command, options)] = started
    assert command == [sys.executable, "-m", "eyelabel.gui", "recording.mat"]
    assert options["creationflags"] == subprocess.CREATE_NO_WINDOW
    assert options["stdout"] == options["stderr"] == subprocess.DEVNULL


@on_windows
def test_the_window_opens_here_when_no_process_can_be_started(monkeypatch, opened_here):
    def refuse(command, **options):
        raise OSError("no more processes")

    monkeypatch.setattr(windowed, "has_console", lambda: True)
    monkeypatch.setattr(subprocess, "Popen", refuse)
    assert windowed.main([]) == 7
    assert opened_here == [[]]


def test_the_command_line_is_read_when_no_arguments_are_given(monkeypatch, opened_here):
    monkeypatch.setattr(windowed, "has_console", lambda: False)
    monkeypatch.setattr(sys, "argv", ["eyelabel-gui", "recording.mat"])
    assert windowed.main() == 7
    assert opened_here == [["recording.mat"]]


def test_whether_there_is_a_console_is_known():
    answer = windowed.has_console()
    assert isinstance(answer, bool)
    if sys.platform != "win32":
        assert answer is False


def test_the_start_command_does_not_load_qt():
    # A fresh interpreter: this one has Qt loaded by the other tests.
    code = (
        "import sys, eyelabel.gui.windowed; "
        "heavy = [m for m in ('PySide6', 'pyqtgraph', 'scipy', 'numpy') if m in sys.modules]; "
        "print(', '.join(heavy))"
    )
    done = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=60, check=True
    )
    assert done.stdout.strip() == ""
