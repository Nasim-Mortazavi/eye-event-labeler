"""The panel right of the plots: event buttons, measurements, counts, navigation.

It shows what the session holds and reports what was pressed. The rules live in
:class:`eyelabel.session.Session`.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from eyelabel.gui import text, theme
from eyelabel.session import Session

PANEL_WIDTH = 310


class SidePanel(QWidget):
    label_requested = Signal(str)  #: an event button: the event type
    back_requested = Signal()
    next_requested = Signal()
    go_to_requested = Signal(int)  #: window number, counted from 1
    undo_requested = Signal()
    continue_requested = Signal()
    plot_requested = Signal()
    export_requested = Signal()
    reviewed_toggled = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._event_buttons: dict[str, QPushButton] = {}
        self._count_labels: dict[str, QLabel] = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 0, 8, 4)
        layout.setSpacing(4)
        # most used first: on a small screen the panel scrolls and the counts go last
        layout.addWidget(self._build_events())
        layout.addWidget(self._build_selection())
        layout.addWidget(self._build_navigation())
        layout.addWidget(self._build_session())
        layout.addWidget(self._build_counts())
        layout.addStretch(1)

    # ------------------------------------------------------------------ build
    def _build_events(self) -> QGroupBox:
        box = QGroupBox("Label the selection as")
        self._events_grid = QGridLayout(box)
        self._events_grid.setSpacing(6)
        return box

    def _build_selection(self) -> QGroupBox:
        box = QGroupBox("Selection")
        layout = QVBoxLayout(box)
        layout.setSpacing(3)
        self.selection_state = QLabel()
        self.selection_state.setStyleSheet("font-weight: 600;")
        self.selection_hint = QLabel()
        self.selection_hint.setObjectName("hint")
        self.selection_hint.setWordWrap(True)
        self.properties_title = QLabel()
        self.properties_title.setStyleSheet("font-weight: 600; margin-top: 6px;")
        layout.addWidget(self.selection_state)
        layout.addWidget(self.selection_hint)
        layout.addWidget(self.properties_title)

        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setVerticalSpacing(2)
        form.setHorizontalSpacing(12)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        self.property_values: list[QLabel] = []
        for name, value in text.properties(None):
            caption = QLabel(name)
            caption.setObjectName("muted")
            shown = QLabel(value)
            shown.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            form.addRow(caption, shown)
            self.property_values.append(shown)
        layout.addLayout(form)
        return box

    def _build_counts(self) -> QGroupBox:
        box = QGroupBox("Labels")
        layout = QVBoxLayout(box)
        layout.setSpacing(3)
        self.total_label = QLabel()
        self.total_label.setStyleSheet("font-weight: 600;")
        layout.addWidget(self.total_label)
        self._counts_grid = QGridLayout()
        self._counts_grid.setContentsMargins(0, 0, 0, 0)
        self._counts_grid.setVerticalSpacing(2)
        self._counts_grid.setHorizontalSpacing(6)
        layout.addLayout(self._counts_grid)
        return box

    def _build_navigation(self) -> QGroupBox:
        box = QGroupBox("Window")
        layout = QVBoxLayout(box)
        buttons = QHBoxLayout()
        self.back_button = _button(
            "\N{BLACK LEFT-POINTING TRIANGLE}  Back", "Previous window (Left)"
        )
        self.next_button = _button("Next  \N{BLACK RIGHT-POINTING TRIANGLE}", "Next window (Right)")
        self.back_button.clicked.connect(self.back_requested)
        self.next_button.clicked.connect(self.next_requested)
        buttons.addWidget(self.back_button)
        buttons.addWidget(self.next_button)
        layout.addLayout(buttons)

        row = QHBoxLayout()
        row.addWidget(QLabel("Window"))
        self.window_box = QSpinBox()
        self.window_box.setKeyboardTracking(False)  # act when the number is complete
        self.window_box.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.window_box.setToolTip("Type a window number and press Enter (Ctrl+G)")
        self.window_box.setMinimumWidth(80)
        self.window_box.valueChanged.connect(self.go_to_requested)
        self.window_total = QLabel()
        row.addWidget(self.window_box)
        row.addWidget(self.window_total)
        row.addStretch(1)
        layout.addLayout(row)
        return box

    def _build_session(self) -> QGroupBox:
        box = QGroupBox("Session")
        layout = QVBoxLayout(box)
        self.undo_button = _button(
            "Undo", "Clear the selection, or else remove the last label (Ctrl+Z)"
        )
        self.continue_button = _button(
            "Continue last session", "Load the labels of the latest saved session (Ctrl+L)"
        )
        self.plot_button = _button(
            "Plot event", "Show the selection, or else the last label, close up (Ctrl+P)"
        )
        self.export_button = _button(
            "Export tables",
            "Write recordings.csv and events.csv for all recordings of the results folder (Ctrl+E)",
        )
        self.undo_button.clicked.connect(self.undo_requested)
        self.continue_button.clicked.connect(self.continue_requested)
        self.plot_button.clicked.connect(self.plot_requested)
        self.export_button.clicked.connect(self.export_requested)
        buttons = QGridLayout()
        buttons.setSpacing(6)
        buttons.addWidget(self.undo_button, 0, 0)
        buttons.addWidget(self.continue_button, 0, 1)
        buttons.addWidget(self.plot_button, 1, 0)
        buttons.addWidget(self.export_button, 1, 1)
        buttons.setColumnStretch(1, 1)
        layout.addLayout(buttons)

        self.reviewed_box = QCheckBox("Recording reviewed")
        self.reviewed_box.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.reviewed_box.setToolTip(
            "Tick when the labels of this recording are final (Ctrl+R).\n"
            "A later change to the labels removes the tick."
        )
        self.reviewed_box.toggled.connect(self.reviewed_toggled)
        self.status_label = QLabel()
        self.status_label.setObjectName("muted")
        row = QHBoxLayout()
        row.addWidget(self.reviewed_box)
        row.addStretch(1)
        row.addWidget(self.status_label)
        layout.addLayout(row)
        return box

    # ------------------------------------------------------------- event types
    def set_event_types(self, event_types: tuple[str, ...]) -> None:
        """One button and one count row per event type, in two columns of buttons."""
        _empty(self._events_grid)
        _empty(self._counts_grid)
        self._event_buttons.clear()
        self._count_labels.clear()
        for position, name in enumerate(event_types):
            color = theme.event_color(name, event_types)
            key = f"  ({position + 1})" if position < 9 else ""
            button = _button(f"{name}{key}", f"Label the selection as {name}")
            button.setStyleSheet(theme.event_button_style(color))
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            button.clicked.connect(
                lambda _checked=False, kind=name: self.label_requested.emit(kind)
            )
            self._events_grid.addWidget(button, position // 2, position % 2)
            self._event_buttons[name] = button
            self._add_count_row(name, color)

    def _add_count_row(self, name: str, color: theme.RGB) -> None:
        """Colour, name and count of one type; two types side by side."""
        position = len(self._count_labels)
        row, column = position // 2, 4 * (position % 2)
        swatch = QLabel()
        swatch.setFixedSize(12, 12)
        swatch.setStyleSheet(f"background-color: {theme.css(color)}; border-radius: 2px;")
        count = QLabel("0")
        count.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._counts_grid.addWidget(swatch, row, column)
        self._counts_grid.addWidget(QLabel(name), row, column + 1)
        self._counts_grid.addWidget(count, row, column + 2)
        self._counts_grid.setColumnStretch(column + 1, 1)
        self._counts_grid.setColumnMinimumWidth(3, 14)  # space between the two halves
        self._count_labels[name] = count

    def event_button(self, event_type: str) -> QPushButton:
        return self._event_buttons[event_type]

    def count_text(self, event_type: str) -> str:
        return self._count_labels[event_type].text()

    # ---------------------------------------------------------------- refresh
    def refresh(self, session: Session | None) -> None:
        """Show the state of the session."""
        self.setEnabled(session is not None)
        if session is None:
            return
        state, hint = text.selection_hint(session)
        self.selection_state.setText(state)
        self.selection_hint.setText(hint)
        event = text.shown_event(session)
        self.properties_title.setText(text.properties_title(event))
        for label, (_name, value) in zip(self.property_values, text.properties(event), strict=True):
            label.setText(value)

        counts = session.counts()
        for name, count in counts.items():
            if name not in self._count_labels:  # a type that has left the settings
                self._add_count_row(name, theme.event_color(name, session.settings.event_types))
            self._count_labels[name].setText(str(count))
        total = len(session.events)
        self.total_label.setText(f"{total} label{'' if total == 1 else 's'} in this recording")

        self.back_button.setEnabled(session.has_previous)
        self.next_button.setEnabled(session.has_next)
        self.window_box.blockSignals(True)
        self.window_box.setRange(1, session.layout.count)
        self.window_box.setValue(session.window_number)
        self.window_box.blockSignals(False)
        self.window_total.setText(f"of {session.layout.count}")

        self.reviewed_box.blockSignals(True)
        self.reviewed_box.setChecked(session.reviewed)
        self.reviewed_box.blockSignals(False)
        self.status_label.setText(str(session.review_status))


def _button(caption: str, tip: str) -> QPushButton:
    button = QPushButton(caption)
    button.setToolTip(tip)
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # the arrow keys stay with the window
    return button


def _empty(grid: QGridLayout) -> None:
    while grid.count():
        widget = grid.takeAt(0).widget()
        if widget is not None:
            widget.deleteLater()
