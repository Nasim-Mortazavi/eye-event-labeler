"""The two analysis plots, each in its own window.

Python counterparts of ``plotButton_Callback_v12.m`` (one event, close up) and
``mainSequencePlot_v12.m`` (peak speed against amplitude for one event type).
The numbers come from :mod:`eyelabel.analysis`; here they are only drawn.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from eyelabel.analysis import CloseUp, MainSequence, main_sequence
from eyelabel.events import Event
from eyelabel.gui import text, theme
from eyelabel.gui.plots import AXIS_LABELS, TEXT_COLOR, match_geometry, set_curve
from eyelabel.kinematics import AXIS_PUPIL

PICTURE_FILTER = "PNG picture (*.png)"
_PICTURE_SCALE = 2  # saved pictures have twice the pixels of the screen, for print
_POINT_COLOR = (26, 77, 204)
_LEFT_OUT_COLOR = (128, 128, 128)
_FIT_COLOR = (214, 48, 49)


class ChartWindow(QDialog):
    """A plot in a window of its own, with "Save picture" and "Close"."""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(780, 540)
        self.chart = pg.PlotWidget(background="w")
        self.chart.setAntialiasing(True)
        self.plot: pg.PlotItem = self.chart.getPlotItem()
        self.plot.setMenuEnabled(False)
        self.plot.hideButtons()
        self.plot.showGrid(x=True, y=True, alpha=theme.GRID_ALPHA)
        for side in ("left", "bottom", "right"):
            axis = self.plot.getAxis(side)
            axis.setPen(pg.mkPen("#5f6368"))
            axis.setTextPen(pg.mkPen(TEXT_COLOR))
            axis.enableAutoSIPrefix(False)  # plain numbers: 0.58 s, not 580 (x0.001)

        self.note = QLabel()
        self.note.setObjectName("muted")
        self.save_button = QPushButton("Save picture\N{HORIZONTAL ELLIPSIS}")
        self.close_button = QPushButton("Close")
        self.save_button.clicked.connect(lambda: self.save_picture())
        self.close_button.clicked.connect(self.close)
        buttons = QHBoxLayout()
        buttons.addWidget(self.note, 1)
        buttons.addWidget(self.save_button)
        buttons.addWidget(self.close_button)

        self.header = QHBoxLayout()  # filled by the window that needs one
        layout = QVBoxLayout(self)
        layout.addLayout(self.header)
        layout.addWidget(self.chart, 1)
        layout.addLayout(buttons)

    def picture_name(self) -> str:
        """File name offered for the picture."""
        return "plot.png"

    def save_picture(self, path: Path | None = None) -> Path | None:
        """Save the plot as a PNG picture. Returns the file, or None if nothing was saved."""
        if path is None:
            path = self._pick_save_file(self.picture_name())
            if path is None:
                return None
        path = Path(path)
        if path.suffix.lower() != ".png":
            path = path.with_name(path.name + ".png")
        pixmap = QPixmap(self.chart.viewport().size() * _PICTURE_SCALE)
        pixmap.fill(Qt.GlobalColor.white)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.chart.render(painter)  # the plot, drawn again at the size of the picture
        painter.end()
        if not pixmap.save(str(path), "PNG"):
            self.note.setText(f"Picture not saved: {path.name} could not be written.")
            return None
        self.note.setText(f"Saved {path.name}.")
        return path

    def _pick_save_file(self, suggested: str) -> Path | None:  # replaced in tests
        name, _ = QFileDialog.getSaveFileName(self, "Save picture", suggested, PICTURE_FILTER)
        return Path(name) if name else None


class EventPlotWindow(ChartWindow):
    """One event close up: the trace of its plot, and the 2D speed on the right axis."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Selected event", parent)
        self.close_up: CloseUp | None = None
        self.plot.setLabel("bottom", "Time (s)", color=TEXT_COLOR)
        self.plot.showAxis("right")
        self.plot.setLabel("right", "2D speed (deg/s)", color=theme.css(theme.SPEED_COLOR))
        self.plot.getAxis("right").setTextPen(pg.mkPen(theme.SPEED_COLOR))

        self.position_curve = pg.PlotDataItem(symbol="o", symbolSize=5)
        self.position_curve.setZValue(10)
        self.plot.addItem(self.position_curve)

        self._speed_view = pg.ViewBox(enableMenu=False)
        self._speed_view.setMouseEnabled(x=False, y=False)
        self._speed_view.setZValue(-10)
        self.plot.scene().addItem(self._speed_view)
        self.plot.getAxis("right").linkToView(self._speed_view)
        self._speed_view.setXLink(self.plot)
        self.plot.vb.sigResized.connect(lambda _vb: match_geometry(self.plot, self._speed_view))
        self.plot.vb.setMouseEnabled(x=False, y=False)
        self.speed_curve = pg.PlotDataItem(pen=pg.mkPen(theme.SPEED_COLOR, width=1.4))
        self.peak_marker = pg.ScatterPlotItem(
            symbol="o", size=14, pen=pg.mkPen(theme.SPEED_COLOR, width=2), brush=None
        )
        self._speed_view.addItem(self.speed_curve)
        self._speed_view.addItem(self.peak_marker)

        self.mid_line = pg.InfiniteLine(
            angle=90,
            movable=False,
            pen=pg.mkPen("k", width=1, style=Qt.PenStyle.DashLine),
            label="Event mid point",
            labelOpts={"position": 0.94, "color": TEXT_COLOR, "anchors": [(0, 0.5), (0, 0.5)]},
        )
        self.plot.addItem(self.mid_line, ignoreBounds=True)

    def show_close_up(self, close_up: CloseUp) -> None:
        self.close_up = close_up
        event = close_up.event
        color = theme.PUPIL_COLOR if event.axis == AXIS_PUPIL else theme.POSITION_COLOR
        self.position_curve.setPen(pg.mkPen(color, width=1.6))
        self.position_curve.setSymbolPen(pg.mkPen(color))
        self.position_curve.setSymbolBrush(pg.mkBrush(color))
        self.plot.setLabel("left", AXIS_LABELS[event.axis], color=theme.css(color))
        self.plot.getAxis("left").setTextPen(pg.mkPen(color))
        self.plot.setTitle(text.close_up_title(event), size="11pt", color=TEXT_COLOR)

        set_curve(self.position_curve, close_up.t, close_up.position, close_up.gap_after)
        set_curve(self.speed_curve, close_up.t, close_up.speed, close_up.gap_after)
        if close_up.peak_time is None:
            self.peak_marker.setData([], [])
        else:
            self.peak_marker.setData([close_up.peak_time], [close_up.peak_speed])
        self.mid_line.setValue(close_up.mid_time)

        self.plot.vb.enableAutoRange()
        self.plot.vb.autoRange(padding=0.06)
        top = close_up.peak_speed if close_up.peak_speed else 1.0
        self._speed_view.setYRange(0, top * 1.12, padding=0)
        match_geometry(self.plot, self._speed_view)
        self.note.setText("")

    def picture_name(self) -> str:
        if self.close_up is None:
            return "event.png"
        event = self.close_up.event
        return f"{event.type}_{event.start_time:.3f}s.png"


class MainSequenceWindow(ChartWindow):
    """Peak speed against amplitude for the events of one type, with a fitted line."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Peak speed vs amplitude", parent)
        self._events: tuple[Event, ...] = ()
        self.sequence: MainSequence | None = None
        self.plot.setLabel("bottom", "Amplitude (deg)", color=TEXT_COLOR)
        self.plot.setLabel("left", "Peak speed (deg/s)", color=TEXT_COLOR)

        self.type_box = QComboBox()
        self.type_box.setMinimumWidth(150)
        self.type_box.currentTextChanged.connect(lambda _name: self.refresh())
        self.header.addWidget(QLabel("Event type"))
        self.header.addWidget(self.type_box)
        self.header.addStretch(1)

        self.legend = self.plot.addLegend(offset=(14, 14), labelTextColor=TEXT_COLOR)
        self.fit_line = pg.PlotDataItem(pen=pg.mkPen(_FIT_COLOR, width=2))
        self.points = pg.ScatterPlotItem(
            symbol="o", size=9, pen=pg.mkPen("k", width=1), brush=pg.mkBrush(_POINT_COLOR)
        )
        self.left_out = pg.ScatterPlotItem(
            symbol="o", size=9, pen=pg.mkPen(_LEFT_OUT_COLOR, width=1.5), brush=None
        )
        for item in (self.fit_line, self.points, self.left_out):
            self.plot.addItem(item)

    @property
    def event_type(self) -> str:
        return self.type_box.currentText()

    def set_events(
        self,
        events: Iterable[Event],
        event_types: Iterable[str],
        event_type: str | None = None,
    ) -> None:
        """The events to plot and the types to choose from. Keeps the chosen type."""
        self._events = tuple(events)
        names = list(event_types)
        names += sorted({event.type for event in self._events} - set(names))
        wanted = event_type or self.event_type
        self.type_box.blockSignals(True)
        self.type_box.clear()
        self.type_box.addItems(names)
        if wanted in names:
            self.type_box.setCurrentText(wanted)
        self.type_box.blockSignals(False)
        self.refresh()

    def refresh(self) -> None:
        kind = self.event_type
        sequence = main_sequence(self._events, kind)
        self.sequence = sequence
        used = ~sequence.is_outlier
        self.points.setData(sequence.amplitude[used], sequence.peak_speed[used])
        self.left_out.setData(
            sequence.amplitude[sequence.is_outlier], sequence.peak_speed[sequence.is_outlier]
        )
        line = sequence.line()
        if line is None:
            self.fit_line.setData([], [])
        else:
            self.fit_line.setData(*line)

        self.legend.clear()
        if line is not None:
            self.legend.addItem(self.fit_line, text.fit_caption(sequence))
        if sequence.count:
            self.legend.addItem(self.points, f"{kind} (n = {int(used.sum())})")
        if sequence.outlier_count:
            self.legend.addItem(self.left_out, f"Left out of fit (n = {sequence.outlier_count})")
        self.legend.setVisible(sequence.count > 0)

        self.plot.setTitle(f"{kind}: peak speed vs. amplitude", size="11pt", color=TEXT_COLOR)
        self.plot.vb.enableAutoRange()
        self.plot.vb.autoRange(padding=0.08)
        self.note.setText(text.main_sequence_note(sequence))

    def picture_name(self) -> str:
        return f"{self.event_type}_peak_speed_vs_amplitude.png"
