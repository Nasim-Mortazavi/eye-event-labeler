"""The three plots of the window on screen: x, y and pupil against time.

Python counterpart of ``plotSegment_v12.m``. It only draws what the session
holds and reports mouse clicks as a time and a plot number; it changes nothing.
"""

from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QFont

from eyelabel.gui import text, theme
from eyelabel.kinematics import AXIS_PUPIL, AXIS_X, AXIS_Y
from eyelabel.session import Session

_LEFT_AXIS_WIDTH = 62
_RIGHT_AXIS_WIDTH = 58
AXIS_LABELS = ("Horizontal position (deg)", "Vertical position (deg)", "Pupil size")
_BAND_ALPHA = 38  # of 255: saved labels as a light band behind the traces
TEXT_COLOR = "#1b1b1b"


class TraceView(pg.GraphicsLayoutWidget):
    """Position (left axis, blue) and speed (right axis, red) for x and y; pupil below."""

    clicked = Signal(float, int)  #: time in seconds, plot (0 = x, 1 = y, 2 = pupil)
    cancel_requested = Signal()  #: right mouse button
    hovered = Signal(int)  #: sample under the mouse, -1 when it is over no plot

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setBackground("w")
        self.setAntialiasing(True)
        self.ci.layout.setContentsMargins(6, 6, 6, 4)
        self.ci.layout.setVerticalSpacing(2)

        self._session: Session | None = None
        self._start = 0  # first sample of the window on screen
        self._times = np.empty(0)
        self._plots: list[pg.PlotItem] = []
        self._speed_views: list[pg.ViewBox] = []
        self._position_curves: list[pg.PlotDataItem] = []
        self._speed_curves: list[pg.PlotDataItem] = []
        self._cursors: list[pg.InfiniteLine] = []
        self._notices: list[pg.TextItem] = []
        self._overlays: list[tuple[pg.PlotItem, pg.GraphicsObject]] = []

        for axis in (AXIS_X, AXIS_Y, AXIS_PUPIL):
            self._add_plot(axis)
        self.scene().sigMouseClicked.connect(self._on_mouse_clicked)
        self.scene().sigMouseMoved.connect(self._on_mouse_moved)

    # ------------------------------------------------------------------ build
    def _add_plot(self, axis: int) -> None:
        plot = self.addPlot(row=axis, col=0)
        plot.setMenuEnabled(False)
        plot.hideButtons()
        plot.vb.setMouseEnabled(x=False, y=False)  # fixed windows, as in V12
        plot.vb.disableAutoRange()
        plot.showGrid(x=True, y=True, alpha=theme.GRID_ALPHA)
        plot.showAxis("right")
        for side in ("left", "right", "bottom"):
            axis_item = plot.getAxis(side)
            axis_item.setPen(pg.mkPen("#5f6368"))
            axis_item.setTextPen(pg.mkPen(TEXT_COLOR))
            axis_item.enableAutoSIPrefix(False)  # plain numbers, never "(x1e+03)"
        plot.getAxis("left").setWidth(_LEFT_AXIS_WIDTH)
        plot.getAxis("right").setWidth(_RIGHT_AXIS_WIDTH)
        is_pupil = axis == AXIS_PUPIL
        trace_color = theme.PUPIL_COLOR if is_pupil else theme.POSITION_COLOR
        plot.setLabel("left", AXIS_LABELS[axis], color=theme.css(trace_color))
        if is_pupil:
            plot.setLabel("bottom", "Time (s)", color=TEXT_COLOR)
            plot.getAxis("right").setStyle(showValues=False)
        else:
            plot.getAxis("bottom").setStyle(showValues=False)
            plot.setLabel("right", "Speed (deg/s)", color=theme.css(theme.SPEED_COLOR))
            plot.getAxis("right").setTextPen(pg.mkPen(theme.SPEED_COLOR))
        if self._plots:
            plot.setXLink(self._plots[0])

        position = pg.PlotDataItem(
            pen=pg.mkPen(trace_color, width=1.2),
            symbol="x" if is_pupil else "+",
            symbolSize=6,
            symbolPen=pg.mkPen(trace_color, width=1),
            symbolBrush=None,
        )
        position.setZValue(10)
        plot.addItem(position)
        self._position_curves.append(position)

        if not is_pupil:  # speed on its own scale, behind the position trace
            speed_view = pg.ViewBox(enableMenu=False)
            speed_view.setMouseEnabled(x=False, y=False)
            speed_view.setZValue(-10)
            plot.scene().addItem(speed_view)
            plot.getAxis("right").linkToView(speed_view)
            speed_view.setXLink(plot)
            speed = pg.PlotDataItem(
                pen=pg.mkPen((*theme.SPEED_COLOR, 150), width=0.8),
                symbol="o",
                symbolSize=4,
                symbolPen=pg.mkPen((*theme.SPEED_COLOR, 190), width=0.8),
                symbolBrush=None,
            )
            speed_view.addItem(speed)
            plot.vb.sigResized.connect(lambda _vb, p=plot, v=speed_view: match_geometry(p, v))
            self._speed_views.append(speed_view)
            self._speed_curves.append(speed)

        cursor = pg.InfiniteLine(angle=90, movable=False, pen=pg.mkPen((90, 90, 90, 110)))
        cursor.setZValue(5)
        cursor.setVisible(False)
        plot.addItem(cursor, ignoreBounds=True)
        self._cursors.append(cursor)

        notice = pg.TextItem("No valid data in this window", color="#8a8f98", anchor=(0.5, 0.5))
        notice.setVisible(False)
        plot.addItem(notice, ignoreBounds=True)
        self._notices.append(notice)
        self._plots.append(plot)

    # ------------------------------------------------------------------- draw
    def show_session(self, session: Session | None) -> None:
        """Draw the window on screen of ``session``: traces, labels, selection."""
        self._session = session
        self._clear_overlays()
        if session is None:
            for curve in (*self._position_curves, *self._speed_curves):
                curve.setData([], [])
            self._plots[0].setTitle(None)
            return

        start, stop = session.window_bounds
        kin = session.kinematics
        t = session.recording.t[start:stop]
        gap_after = kin.gap_after[start:stop]
        self._start, self._times = start, t
        t_range = _padded(float(t[0]), float(t[-1]), 0.01, minimum_span=1.0)
        self._plots[0].setTitle(text.window_title(session), size="10pt", color=TEXT_COLOR)

        for axis, plot in enumerate(self._plots):
            trace = kin.position(axis)[start:stop]
            valid = np.isfinite(trace)
            set_curve(self._position_curves[axis], t, trace, gap_after)
            low, high = _span(trace[valid])
            headroom = 0.16 if axis == AXIS_X else 0.08  # the top plot carries the type names
            y_range = (low - 0.08 * (high - low), high + headroom * (high - low))
            plot.vb.setRange(xRange=t_range, yRange=y_range, padding=0)
            self._notices[axis].setVisible(not valid.any())
            self._notices[axis].setPos(sum(t_range) / 2, sum(y_range) / 2)

        for axis, (view, curve) in enumerate(
            zip(self._speed_views, self._speed_curves, strict=True)
        ):
            speed = np.abs((kin.vx, kin.vy)[axis][start:stop])
            set_curve(curve, t, speed, gap_after)
            finite = speed[np.isfinite(speed)]
            top = float(finite.max()) if finite.size and finite.max() > 0 else 1.0
            view.setYRange(0, top * 1.08, padding=0)
            match_geometry(self._plots[axis], view)

        self._draw_labels(session, start, stop)
        self._draw_selection(session, start, stop)

    def _draw_labels(self, session: Session, start: int, stop: int) -> None:
        """Saved labels: a light band and a thick line on all three plots, the type on top."""
        t = session.recording.t
        for event in session.events_overlapping(start, stop):
            color = theme.event_color(event.type, session.settings.event_types)
            first = max(event.start_index, start)
            last = min(event.end_index, stop - 1)
            for axis, plot in enumerate(self._plots):
                band = pg.LinearRegionItem(
                    values=(t[first], t[last]),
                    movable=False,
                    brush=QColor(*color, _BAND_ALPHA),
                    pen=pg.mkPen(None),
                )
                band.setZValue(1)
                self._add_overlay(plot, band)
                self._add_trace_overlay(session, axis, first, last, color, width=3.0, dots=True)
            name = pg.TextItem(event.type, color=color, anchor=(0, 0))
            font = QFont(name.textItem.font())
            font.setBold(True)
            font.setPointSizeF(8.5)
            name.setFont(font)
            name.setPos(t[first], self._plots[0].vb.viewRange()[1][1])
            name.setZValue(30)
            self._add_overlay(self._plots[0], name)

    def _draw_selection(self, session: Session, start: int, stop: int) -> None:
        """The selection in progress: dashed lines at its ends, the stretch in black."""
        pending = session.pending
        if pending is None:
            return
        t = session.recording.t
        dashed = pg.mkPen(theme.SELECTION_COLOR, width=1.4, style=Qt.PenStyle.DashLine)
        for sample in (pending.first, pending.last):
            if sample is None or not start <= sample < stop:
                continue
            for plot in self._plots:
                line = pg.InfiniteLine(pos=t[sample], angle=90, movable=False, pen=dashed)
                line.setZValue(25)
                self._add_overlay(plot, line)
        if pending.last is None:
            return
        first, last = max(pending.first, start), min(pending.last, stop - 1)
        if first > last:
            return  # the selection lies in other windows
        for axis in range(len(self._plots)):
            self._add_trace_overlay(session, axis, first, last, theme.SELECTION_COLOR, width=2.5)

    def _add_trace_overlay(
        self,
        session: Session,
        axis: int,
        first: int,
        last: int,
        color: theme.RGB,
        *,
        width: float,
        dots: bool = False,
    ) -> None:
        """The trace of one plot between two samples, drawn again in a colour."""
        span = slice(first, last + 1)
        item = pg.PlotDataItem(
            pen=pg.mkPen(color, width=width),
            symbol="o" if dots else None,
            symbolSize=5,
            symbolPen=pg.mkPen(color),
            symbolBrush=pg.mkBrush(color),
        )
        set_curve(
            item,
            session.recording.t[span],
            session.kinematics.position(axis)[span],
            session.kinematics.gap_after[span],
        )
        item.setZValue(20)
        self._add_overlay(self._plots[axis], item)

    def _add_overlay(self, plot: pg.PlotItem, item: pg.GraphicsObject) -> None:
        plot.addItem(item, ignoreBounds=True)
        self._overlays.append((plot, item))

    def _clear_overlays(self) -> None:
        for plot, item in self._overlays:
            plot.removeItem(item)
        self._overlays.clear()

    # ------------------------------------------------------------------ mouse
    def _locate(self, scene_position: QPointF) -> tuple[int, float] | None:
        """Plot under a point of the scene and the time there, or None."""
        for axis, plot in enumerate(self._plots):
            if plot.vb.sceneBoundingRect().contains(scene_position):
                return axis, float(plot.vb.mapSceneToView(scene_position).x())
        return None

    def _on_mouse_clicked(self, event) -> None:
        if self._session is None or event.double():
            return  # the second half of a double-click is not another point
        if event.button() == Qt.MouseButton.RightButton:
            self.cancel_requested.emit()
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        found = self._locate(event.scenePos())
        if found is not None:
            axis, time = found
            self.clicked.emit(time, axis)

    def _on_mouse_moved(self, scene_position: QPointF) -> None:
        found = self._locate(scene_position) if self._session is not None else None
        if found is None or self._times.size == 0:
            for cursor in self._cursors:
                cursor.setVisible(False)
            self.hovered.emit(-1)
            return
        nearest = int(np.argmin(np.abs(self._times - found[1])))
        for cursor in self._cursors:
            cursor.setPos(float(self._times[nearest]))
            cursor.setVisible(True)
        self.hovered.emit(self._start + nearest)

    def leaveEvent(self, event) -> None:
        for cursor in self._cursors:
            cursor.setVisible(False)
        self.hovered.emit(-1)
        super().leaveEvent(event)

    # ------------------------------------------------------------- for tests
    def scene_point(self, axis: int, time: float) -> QPointF:
        """Where a time lies in a plot, in scene coordinates (middle of its height)."""
        view = self._plots[axis].vb
        middle = sum(view.viewRange()[1]) / 2
        return view.mapViewToScene(QPointF(time, middle))

    def time_range(self) -> tuple[float, float]:
        low, high = self._plots[0].vb.viewRange()[0]
        return float(low), float(high)

    def overlay_count(self) -> int:
        return len(self._overlays)


# --------------------------------------------------------------------- helpers
def match_geometry(plot: pg.PlotItem, view: pg.ViewBox) -> None:
    """Keep the speed view exactly over the plot it belongs to."""
    view.setGeometry(plot.vb.sceneBoundingRect())
    view.linkedViewChanged(plot.vb, view.XAxis)


def set_curve(
    curve: pg.PlotDataItem, t: np.ndarray, values: np.ndarray, gap_after: np.ndarray
) -> None:
    """Show the valid samples; join neighbours only, never across a gap."""
    keep = np.flatnonzero(np.isfinite(values))
    if keep.size == 0:
        curve.setData([], [])
        return
    joined = np.zeros(keep.size, dtype=np.int32)
    neighbours = (np.diff(keep) == 1) & ~gap_after[keep[:-1]]
    joined[:-1] = neighbours
    curve.setData(t[keep], values[keep], connect=joined)


def _span(values: np.ndarray) -> tuple[float, float]:
    """Lowest and highest value, never the same number."""
    if values.size == 0:
        return 0.0, 1.0
    low, high = float(values.min()), float(values.max())
    if high - low < 1e-9:
        return low - 0.5, high + 0.5
    return low, high


def _padded(low: float, high: float, share: float, minimum_span: float) -> tuple[float, float]:
    if not high > low:
        return low, low + minimum_span  # a window of one sample
    margin = share * (high - low)
    return low - margin, high + margin
