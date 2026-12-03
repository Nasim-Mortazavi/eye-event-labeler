"""The words and numbers of the window (no Qt needed)."""

from __future__ import annotations

from eyelabel.gui import text
from eyelabel.session import Session


def test_selection_hint_follows_the_selection(session: Session):
    assert text.selection_hint(session) == (
        "No selection",
        "Click the start of an event, then its end.",
    )
    session.click(0.9, 0)
    assert text.selection_hint(session) == (
        "Start 0.900 s",
        "Click the end point (Esc cancels).",
    )
    session.click(1.15, 0)
    state, hint = text.selection_hint(session)
    assert state == "Start 0.900 s   End 1.150 s"
    assert "event button" in hint


def test_measurement_box_shows_the_selection_then_the_last_label(session: Session):
    assert text.shown_event(session) is None
    assert text.properties_title(None) == "No selection or label yet"
    assert all(value == text.MISSING for _name, value in text.properties(None))

    session.click(0.9, 0)
    session.click(1.15, 0)
    preview = text.shown_event(session)
    assert text.properties_title(preview) == "Selection  \N{MIDDLE DOT}  x plot"
    session.label("Saccade")
    assert text.properties_title(text.shown_event(session)) == "Saccade  \N{MIDDLE DOT}  x plot"


def test_properties_have_units_and_a_dash_for_missing_numbers(session: Session):
    session.click(0.9, 0)
    session.click(1.15, 0)
    session.label("Saccade")
    rows = dict(text.properties(session.events[0]))
    assert rows["Duration"] == "250.0 ms"
    assert rows["Amplitude 2D"].endswith("\N{DEGREE SIGN}")
    assert rows["Peak speed 2D"].endswith(" \N{DEGREE SIGN}/s")
    assert rows["Peak acceleration 2D"].endswith("/s\N{SUPERSCRIPT TWO}")
    assert list(rows) == [name for name, _value in text.properties(None)]

    session.go_to(2)
    session.select(500, 2)  # the pupil plot, over invalid samples
    session.select(515, 2)
    session.label("Noise")
    rows = dict(text.properties(session.events[1]))
    assert rows["Amplitude 2D"] == text.MISSING
    assert rows["Peak speed on axis"] == text.MISSING
    assert rows["Duration"] == "125.0 ms"


def test_pupil_plot_numbers_are_not_called_degrees(session: Session):
    session.select(600, 2)
    session.select(700, 2)
    session.label("Fixation")
    rows = dict(text.properties(session.events[0]))
    assert "\N{DEGREE SIGN}" not in rows["Amplitude on plot"]
    assert rows["Mean velocity on plot"].endswith(" /s")
    assert text.properties_title(session.events[0]).endswith("pupil plot")


def test_window_title_names_window_time_and_trial(session: Session):
    assert text.window_title(session).split("   \N{MIDDLE DOT}   ") == [
        "Window 1 of 6",
        "0.000 \N{EN DASH} 1.992 s",
        "trial 1",
    ]
    session.go_to(1)  # samples 240..479: the end of trial 1 and the start of trial 2
    assert text.window_title(session).endswith("trials 1\N{EN DASH}2")


def test_readout_and_summary(session: Session):
    readout = text.sample_readout(session, 120)
    assert readout.startswith("t 1.000 s    x ")
    assert "speed" in readout
    assert "pupil" in readout
    assert f"x {text.MISSING}" in text.sample_readout(session, 505)  # an invalid sample
    assert text.recording_summary(session).startswith("SelfTest  \N{MIDDLE DOT}  left eye")
    assert "120 Hz" in text.recording_summary(session)


def test_number_formatting():
    assert text.number(1.234, "{:.1f}", " ms") == "1.2 ms"
    assert text.number(float("nan"), "{:.1f}", " ms") == text.MISSING
    assert "Ctrl+Z" in text.HOW_TO_LABEL
