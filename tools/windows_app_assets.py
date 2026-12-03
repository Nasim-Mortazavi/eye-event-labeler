"""Write the icon and the version details of the standalone Windows program.

usage: python tools/windows_app_assets.py <folder>

Writes ``app.ico`` (the icon the window draws for itself, in the sizes Windows
asks for) and ``version_info.txt`` (what Windows shows under Properties >
Details). Used by ``tools/build_windows_app.ps1``.
"""

from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

ICON_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)

VERSION_INFO = """\
VSVersionInfo(
    ffi=FixedFileInfo(
        filevers={numbers}, prodvers={numbers},
        mask=0x3F, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0),
    ),
    kids=[
        StringFileInfo([StringTable("040904B0", [
            StringStruct("FileDescription", "{name}"),
            StringStruct("ProductName", "{name}"),
            StringStruct("FileVersion", "{version}"),
            StringStruct("ProductVersion", "{version}"),
            StringStruct("InternalName", "{name}"),
            StringStruct("OriginalFilename", "{name}.exe"),
        ])]),
        VarFileInfo([VarStruct("Translation", [0x0409, 1200])]),
    ],
)
"""


def icon_file(pictures: dict[int, bytes]) -> bytes:
    """An .ico file from PNG pictures by size (Windows reads PNG inside .ico)."""
    header = struct.pack("<HHH", 0, 1, len(pictures))
    entries, data = b"", b""
    offset = len(header) + 16 * len(pictures)
    for size, png in sorted(pictures.items()):
        side = 0 if size >= 256 else size  # 0 stands for 256
        entries += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(png), offset)
        data += png
        offset += len(png)
    return header + entries + data


def version_numbers(version: str) -> tuple[int, int, int, int]:
    """``"1.2.3"`` as the four numbers Windows wants; what is not a number counts as 0."""
    parts = [int(part) if part.isdigit() else 0 for part in version.split(".")[:4]]
    return tuple(parts + [0] * (4 - len(parts)))


def icon_pictures() -> dict[int, bytes]:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")  # no window is shown
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtGui import QGuiApplication

    from eyelabel.gui import theme

    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    pictures = {}
    for size in ICON_SIZES:
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        theme.app_icon_pixmap(size).save(buffer, "PNG")
        pictures[size] = bytes(buffer.data())
    del app
    return pictures


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    from eyelabel import __version__
    from eyelabel.gui.main_window import APP_NAME

    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "app.ico").write_bytes(icon_file(icon_pictures()))
    (folder / "version_info.txt").write_text(
        VERSION_INFO.format(
            name=APP_NAME, version=__version__, numbers=version_numbers(__version__)
        ),
        encoding="utf-8",
    )
    print(f"{APP_NAME} {__version__}")  # the build script reads this line
    return 0


if __name__ == "__main__":
    sys.exit(main())
