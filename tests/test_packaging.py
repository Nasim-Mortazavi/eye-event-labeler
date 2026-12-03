"""The helpers behind the standalone Windows program (``tools/``)."""

from __future__ import annotations

import importlib.util
import struct
import sys
from pathlib import Path
from types import ModuleType

import pytest

from eyelabel.gui import theme

TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"


def load_tool(name: str) -> ModuleType:
    """A script of the tools folder as a module (the folder is not a package)."""
    spec = importlib.util.spec_from_file_location(name, TOOLS_DIR / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def assets() -> ModuleType:
    return load_tool("windows_app_assets")


def test_icon_file_holds_every_picture(assets):
    pictures = {16: b"small", 256: b"the large one", 48: b"medium"}

    icon = assets.icon_file(pictures)

    reserved, kind, count = struct.unpack_from("<HHH", icon, 0)
    assert (reserved, kind, count) == (0, 1, 3)
    found = {}
    for position in range(count):
        width, height, _, _, planes, bits, length, offset = struct.unpack_from(
            "<BBBBHHII", icon, 6 + 16 * position
        )
        assert width == height
        assert (planes, bits) == (1, 32)
        found[width or 256] = icon[offset : offset + length]  # 0 stands for 256
    assert found == pictures
    assert len(icon) == 6 + 16 * 3 + sum(len(data) for data in pictures.values())


def test_version_numbers_for_windows(assets):
    assert assets.version_numbers("0.1.0") == (0, 1, 0, 0)
    assert assets.version_numbers("2.10") == (2, 10, 0, 0)
    assert assets.version_numbers("1.2.3.4.5") == (1, 2, 3, 4)
    assert assets.version_numbers("1.2.0rc1") == (1, 2, 0, 0)


def test_icon_is_drawn_at_the_size_asked_for(qapp):
    for size in (16, 64, 256):
        picture = theme.app_icon_pixmap(size)
        assert (picture.width(), picture.height()) == (size, size)
        image = picture.toImage()
        assert image.pixelColor(0, 0).alpha() == 0  # the corner is see-through
        assert image.pixelColor(size // 2, size // 2).alpha() == 255  # the pupil
    assert not theme.app_icon().isNull()


def test_the_program_uses_the_settings_file_next_to_it(monkeypatch, tmp_path):
    program = load_tool("windows_app")
    beside = tmp_path / "program" / "eyelabel.toml"
    elsewhere = tmp_path / "elsewhere"
    beside.parent.mkdir()
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    monkeypatch.setattr(sys, "executable", str(beside.with_name("Eye Event Labeler.exe")))

    monkeypatch.setattr(sys, "argv", ["program", "recording.mat"])
    assert program.arguments() == ["recording.mat"]  # no settings file anywhere

    beside.write_text("", encoding="utf-8")
    assert program.arguments() == ["recording.mat", "--settings", str(beside)]

    monkeypatch.setattr(sys, "argv", ["program", "--settings", "mine.toml"])
    assert program.arguments() == ["--settings", "mine.toml"]  # what was asked for wins

    monkeypatch.setattr(sys, "argv", ["program"])
    (elsewhere / "eyelabel.toml").write_text("", encoding="utf-8")
    assert program.arguments() == []  # the one of the current folder is found later
