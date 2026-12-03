"""``python -m eyelabel.gui``: the labelling window, opened in this process.

What goes wrong before the window is up is shown in a message box. The
``eyelabel-gui`` command (``eyelabel.gui.windowed``) is the same window without
a console window.
"""

from eyelabel.gui.app import main

raise SystemExit(main())
