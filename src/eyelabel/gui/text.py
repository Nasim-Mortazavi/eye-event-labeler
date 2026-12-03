"""The words and numbers shown in the window. No Qt here, so it is easy to test."""

from __future__ import annotations

import math

from eyelabel.analysis import MainSequence
from eyelabel.events import Event
from eyelabel.kinematics import AXIS_PUPIL
from eyelabel.session import Session

MISSING = "\N{EN DASH}"  # shown for a number that could not be measured
DEGREE = "\N{DEGREE SIGN}"
PLOT_NAMES: tuple[str, ...] = ("x plot", "y plot", "pupil plot")

HOW_TO_LABEL = """\
<h3>How to label</h3>
<ol>
<li>Click the start of an event in any of the three plots, then its end
    (either order). Only the time of a click is used, snapped to the nearest
    sample; the numbers come from the data between the two samples.</li>
<li>Press an event button, or its number key.</li>
</ol>
<p>A start point survives going to another window, so an event can cross a
window edge. Labelling the same two samples again changes the type.</p>
<p>Labels are saved automatically after every change. Closing the window
loses nothing.</p>
<h3>Keys</h3>
<table cellspacing="6">
<tr><td><b>1</b> to <b>9</b></td><td>label the selection</td></tr>
<tr><td><b>Right</b> / <b>Left</b></td><td>next / previous window</td></tr>
<tr><td><b>Home</b> / <b>End</b></td><td>first / last window</td></tr>
<tr><td><b>Ctrl+G</b></td><td>go to a window</td></tr>
<tr><td><b>Esc</b> or right-click</td><td>cancel the selection</td></tr>
<tr><td><b>Ctrl+Z</b></td><td>clear the selection, or else remove the last label</td></tr>
<tr><td><b>Ctrl+L</b></td><td>continue from the last saved session</td></tr>
<tr><td><b>Ctrl+R</b></td><td>mark the recording as reviewed</td></tr>
<tr><td><b>Ctrl+P</b></td><td>plot the selection, or else the last label, close up</td></tr>
<tr><td><b>Ctrl+M</b></td><td>plot peak speed against amplitude for one event type</td></tr>
<tr><td><b>Ctrl+E</b></td><td>export the recording and event tables</td></tr>
</table>
"""
NOTHING_TO_PLOT = "Nothing to plot: select or label an event first."


def number(value: float, pattern: str, unit: str = "") -> str:
    """A number for the screen; a dash when it could not be measured."""
    if value is None or math.isnan(value):
        return MISSING
    return pattern.format(value) + unit


def selection_hint(session: Session) -> tuple[str, str]:
    """Where the selection stands, and what to do next."""
    pending = session.pending
    t = session.recording.t
    if pending is None:
        return "No selection", "Click the start of an event, then its end."
    if pending.last is None:
        return f"Start {t[pending.first]:.3f} s", "Click the end point (Esc cancels)."
    return (
        f"Start {t[pending.first]:.3f} s   End {t[pending.last]:.3f} s",
        "Press an event button or its number key.",
    )


def properties_title(event: Event | None) -> str:
    if event is None:
        return "No selection or label yet"
    return f"{event.type}  \N{MIDDLE DOT}  {PLOT_NAMES[event.axis]}"


def properties(event: Event | None) -> list[tuple[str, str]]:
    """The measurements of a selection or label, as (name, value) rows."""
    names = (
        "Duration",
        "Amplitude 2D",
        "Amplitude on plot",
        "Peak speed 2D",
        "Peak speed on axis",
        "Mean velocity on plot",
        "Peak acceleration 2D",
    )
    if event is None:
        return [(name, MISSING) for name in names]
    on_gaze_plot = event.axis != AXIS_PUPIL
    values = (
        number(event.duration * 1000, "{:.1f}", " ms"),
        number(event.amp_2d, "{:.2f}", "\N{DEGREE SIGN}"),
        number(event.delta, "{:.2f}", "\N{DEGREE SIGN}" if on_gaze_plot else ""),
        number(event.max_speed, "{:.1f}", " \N{DEGREE SIGN}/s"),
        number(event.max_speed_axis, "{:.1f}", " \N{DEGREE SIGN}/s"),
        number(event.mean_velocity, "{:.1f}", " \N{DEGREE SIGN}/s" if on_gaze_plot else " /s"),
        number(event.max_acceleration, "{:.0f}", " \N{DEGREE SIGN}/s\N{SUPERSCRIPT TWO}"),
    )
    return list(zip(names, values, strict=True))


def shown_event(session: Session) -> Event | None:
    """What the measurement box shows: the finished selection, else the last label."""
    preview = session.preview()
    if preview is not None:
        return preview
    return session.events[-1] if session.events else None


def window_title(session: Session) -> str:
    """Heading of the plots: which window, which stretch of time, which trial(s)."""
    start, stop = session.window_bounds
    t = session.recording.t
    trials = session.recording.trial_id[start:stop]
    first, last = int(trials[0]), int(trials[-1])
    trial = f"trial {first}" if first == last else f"trials {first}\N{EN DASH}{last}"
    return (
        f"Window {session.window_number} of {session.layout.count}"
        f"   \N{MIDDLE DOT}   {t[start]:.3f} \N{EN DASH} {t[stop - 1]:.3f} s"
        f"   \N{MIDDLE DOT}   {trial}"
    )


def sample_readout(session: Session, sample: int) -> str:
    """The values under the mouse."""
    rec, kin = session.recording, session.kinematics
    x = number(float(kin.x_deg[sample]), "{:.2f}", DEGREE)
    y = number(float(kin.y_deg[sample]), "{:.2f}", DEGREE)
    speed = number(float(kin.speed[sample]), "{:.0f}", f" {DEGREE}/s")
    pupil = number(float(kin.pupil[sample]), "{:.2f}")
    return f"t {rec.t[sample]:.3f} s    x {x}    y {y}    speed {speed}    pupil {pupil}"


def recording_summary(session: Session) -> str:
    """One line about the recording, for the status bar."""
    rec = session.recording
    return (
        f"{rec.subject_id}  \N{MIDDLE DOT}  {rec.eye} eye  \N{MIDDLE DOT}  "
        f"{rec.sampling_rate:.0f} Hz  \N{MIDDLE DOT}  {rec.duration / 60:.1f} min"
    )


# ------------------------------------------------------------ analysis plots
def close_up_title(event: Event) -> str:
    """Heading of the close-up of one event: type, duration, amplitude, peak speed."""
    duration = number(event.duration * 1000, "{:.0f}", " ms")
    amplitude = number(event.amp_2d, "{:.2f}", " deg")
    peak = number(event.max_speed, "{:.0f}", " deg/s")
    return f"{event.type}: {duration}, {amplitude}, peak {peak}"


def fit_caption(sequence: MainSequence) -> str:
    """The fitted line in words, for the legend."""
    slope, intercept = sequence.fit
    sign = "+" if intercept >= 0 else "\N{MINUS SIGN}"
    return f"Linear fit: y = {slope:.2f}x {sign} {abs(intercept):.2f}"


def main_sequence_note(sequence: MainSequence) -> str:
    """One line under the plot of peak speed against amplitude: what is shown, what is not."""
    kind = sequence.event_type
    if sequence.count == 0:
        parts = [f"No {kind} events to plot"]
    else:
        parts = [f"{sequence.count} {kind} event{'' if sequence.count == 1 else 's'}"]
        if sequence.outlier_count:
            parts.append(f"{sequence.outlier_count} left out of the fit")
        if sequence.fit is None:
            parts.append("no line: it needs 3 events and 2 different amplitudes")
    if sequence.unmeasured:
        parts.append(f"{sequence.unmeasured} without amplitude or peak speed not shown")
    return "  \N{MIDDLE DOT}  ".join(parts)
