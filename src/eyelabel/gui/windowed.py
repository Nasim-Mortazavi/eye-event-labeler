"""``eyelabel-gui``: the labelling window as a program without a console window.

A program with windows is expected to start like any other one on the desktop:
no console window next to it, and a terminal it was started from is free again
at once. On Windows this depends on how Python itself was started. The window
is therefore opened in this process only when the process has no console; a
process that has one starts the window as a process of its own, without a
console window, and ends.

This module must stay light: Qt is loaded only by the process that shows the
window.
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Sequence

WINDOW_MODULE = "eyelabel.gui"  # ``python -m eyelabel.gui`` opens the window in its own process


def main(argv: Sequence[str] | None = None) -> int:
    """Open the labelling window without a console window. Returns the exit code."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    if has_console() and start_without_console(arguments):
        return 0
    from eyelabel.gui.app import main as open_window  # loads Qt

    return open_window(arguments)


def has_console() -> bool:
    """Whether this process is attached to a console. Never the case off Windows,
    where a terminal does not open by itself."""
    if sys.platform != "win32":
        return False
    import ctypes

    attached = (ctypes.c_uint32 * 1)()
    return ctypes.windll.kernel32.GetConsoleProcessList(attached, 1) > 0


def start_without_console(arguments: Sequence[str]) -> bool:
    """Start the window as a process of its own that has no console window.

    False if that is not possible; the window is then opened in this process.
    """
    if sys.platform != "win32" or not sys.executable:
        return False
    try:
        subprocess.Popen(
            [sys.executable, "-m", WINDOW_MODULE, *arguments],
            creationflags=subprocess.CREATE_NO_WINDOW,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        return False
    return True


if __name__ == "__main__":  # ``python -m eyelabel.gui.windowed`` is ``eyelabel-gui``
    raise SystemExit(main())
