"""Entry script of the standalone Windows program.

``tools/build_windows_app.ps1`` gives this file to PyInstaller. The program it
makes opens the labelling window, like the ``eyelabel-gui`` command. One thing
is added: a settings file ``eyelabel.toml`` next to the program is used when
the program is started from another folder (a shortcut, the Start menu).
"""

import sys
from pathlib import Path

from eyelabel.cli import DEFAULT_SETTINGS_FILE
from eyelabel.gui.app import main


def arguments() -> list[str]:
    given = sys.argv[1:]
    beside_program = Path(sys.executable).with_name(DEFAULT_SETTINGS_FILE)
    asked = "--settings" in given or Path(DEFAULT_SETTINGS_FILE).is_file()
    if not asked and beside_program.is_file():
        return [*given, "--settings", str(beside_program)]
    return given


if __name__ == "__main__":
    sys.exit(main(arguments()))
