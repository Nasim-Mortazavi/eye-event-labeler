"""Colours and the look of the application."""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPalette, QPen, QPixmap
from PySide6.QtWidgets import QApplication

RGB = tuple[int, int, int]

#: Colour of each event type, on the traces and on its button (as in V12).
EVENT_COLORS: dict[str, RGB] = {
    "Saccade": (0, 153, 0),
    "Smooth": (217, 0, 217),
    "Fixation": (0, 166, 204),
    "OKN": (230, 128, 0),
    "SaccSmooth": (115, 51, 179),
    "Noise": (115, 115, 115),
}
#: Colours for event types added in the settings, in order.
EXTRA_EVENT_COLORS: tuple[RGB, ...] = ((176, 58, 46), (0, 119, 182), (139, 115, 0), (51, 51, 51))

POSITION_COLOR: RGB = (26, 77, 204)
SPEED_COLOR: RGB = (214, 48, 49)
PUPIL_COLOR: RGB = (40, 40, 40)
SELECTION_COLOR: RGB = (0, 0, 0)
GRID_ALPHA = 0.18

_BUTTON_TINT = 0.6  # how far an event button is lightened towards white


def event_color(event_type: str, event_types: tuple[str, ...] = ()) -> RGB:
    """Colour of an event type. Unknown types get their own, by position in the settings."""
    if event_type in EVENT_COLORS:
        return EVENT_COLORS[event_type]
    extra = [name for name in event_types if name not in EVENT_COLORS]
    if event_type in extra:
        return EXTRA_EVENT_COLORS[extra.index(event_type) % len(EXTRA_EVENT_COLORS)]
    return EXTRA_EVENT_COLORS[-1]


def tint(color: RGB, amount: float = _BUTTON_TINT) -> RGB:
    """The colour lightened towards white (V12: col + (1 - col) * 0.6)."""
    r, g, b = (round(part + (255 - part) * amount) for part in color)
    return r, g, b


def css(color: RGB) -> str:
    return f"rgb({color[0]}, {color[1]}, {color[2]})"


def event_button_style(color: RGB) -> str:
    """Style sheet of the button of one event type."""
    return (
        "QPushButton {"
        f" background-color: {css(tint(color))}; border: 1px solid {css(color)};"
        " border-radius: 4px; padding: 7px 6px; font-weight: 600; color: #1b1b1b; }"
        f"QPushButton:hover {{ background-color: {css(tint(color, 0.45))}; }}"
        f"QPushButton:pressed {{ background-color: {css(tint(color, 0.25))}; }}"
        "QPushButton:disabled { background-color: #ececec; border-color: #cfcfcf;"
        " color: #9a9a9a; }"
    )


APP_STYLE = """
QGroupBox {
    font-weight: 600; border: 1px solid #d5d8dc; border-radius: 6px;
    margin-top: 10px; padding: 8px 8px 6px 8px; background: #ffffff;
}
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; color: #2c3e50; }
QStatusBar { background: #f4f5f7; border-top: 1px solid #d5d8dc; }
QStatusBar::item { border: none; }
QLabel#hint { color: #1a4dcc; }
QLabel#muted { color: #6b7280; }
QLabel#saveFailed { color: #b00020; font-weight: 600; }
QLabel#welcomeTitle { font-size: 20pt; font-weight: 600; color: #2c3e50; }
"""


def apply_theme(app: QApplication) -> None:
    """The same light look on every computer, whatever the system theme is."""
    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#f4f5f7"))
    palette.setColor(QPalette.ColorRole.WindowText, QColor("#1b1b1b"))
    palette.setColor(QPalette.ColorRole.Base, QColor("#ffffff"))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#f0f2f5"))
    palette.setColor(QPalette.ColorRole.Text, QColor("#1b1b1b"))
    palette.setColor(QPalette.ColorRole.Button, QColor("#e9ebef"))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor("#1b1b1b"))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor("#ffffff"))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor("#1b1b1b"))
    palette.setColor(QPalette.ColorRole.Highlight, QColor("#1a4dcc"))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor("#8a8f98"))
    disabled = QPalette.ColorGroup.Disabled
    for role in (
        QPalette.ColorRole.WindowText,
        QPalette.ColorRole.Text,
        QPalette.ColorRole.ButtonText,
    ):
        palette.setColor(disabled, role, QColor("#9a9a9a"))
    app.setPalette(palette)
    font = QFont("Segoe UI", 10)
    app.setFont(font)
    app.setStyleSheet(APP_STYLE)
    app.setWindowIcon(app_icon())


def app_icon() -> QIcon:
    """A small drawn icon: an eye with a gaze trace colour."""
    return QIcon(app_icon_pixmap())


def app_icon_pixmap(size: int = 64) -> QPixmap:
    """The icon as a square picture of the given size in pixels."""
    pixmap = QPixmap(size, size)
    pixmap.fill(QColor(0, 0, 0, 0))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(size / 64, size / 64)  # the drawing below is on a 64 x 64 grid
    painter.setPen(QPen(QColor(*POSITION_COLOR), 5))
    painter.setBrush(QColor("#ffffff"))
    painter.drawEllipse(4, 16, 56, 32)
    painter.setPen(QPen(QColor(*POSITION_COLOR), 1))
    painter.setBrush(QColor(*POSITION_COLOR))
    painter.drawEllipse(22, 22, 20, 20)
    painter.setBrush(QColor("#ffffff"))
    painter.drawEllipse(33, 25, 6, 6)
    painter.end()
    return pixmap
