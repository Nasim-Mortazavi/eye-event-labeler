"""The workflow rules, with the same cases as V12's selfTest."""

from __future__ import annotations

import dataclasses
import math

import pytest

from eyelabel.errors import DataError
from eyelabel.events import Label, measure_event
from eyelabel.session import ReviewStatus, Selection, Session

from .conftest import N_SAMPLES, REFERENCE_FILE

SACCADE = (0.90, 1.15)  # seconds: samples 108 and 138, in window 1


def label(session: Session, kind: str, start: float, end: float, axis: int = 0):
    session.click(start, axis)
    session.click(end, axis)
    return session.label(kind)


# ------------------------------------------------------------------ at start
def test_a_new_session_is_empty(session):
    assert session.events == ()
    assert session.pending is None
    assert session.window == 0
    assert session.window_number == 1
    assert session.window_bounds == (0, 240)
    assert session.layout.count == 6
    assert not session.has_previous
    assert session.has_next
    assert session.review_status is ReviewStatus.NOT_STARTED
    assert session.revision == 0
    assert session.counts() == dict.fromkeys(session.settings.event_types, 0)
    assert session.preview() is None


def test_session_from_a_recording_file(reference_settings):
    session = Session.from_settings(reference_settings)
    assert session.recording.n_samples == 3270
    assert session.recording.source == REFERENCE_FILE
    assert session.layout.count == 7


# ----------------------------------------------------------------- selection
def test_a_click_snaps_to_the_nearest_sample(session):
    session.click(0.9004, 0)  # samples are 1/120 s apart: 0.9000 is sample 108
    assert session.pending == Selection(108, None, 0)
    assert not session.pending.is_complete


def test_a_click_outside_the_window_takes_its_first_or_last_sample(session):
    session.click(-5.0, 0)
    assert session.pending.first == 0
    session.cancel_selection()
    session.click(99.0, 1)  # window 1 ends at sample 239
    assert session.pending == Selection(239, None, 1)


def test_two_clicks_make_a_selection_in_either_order(session):
    session.click(SACCADE[1], 0)
    outcome = session.click(SACCADE[0], 0)
    assert outcome.message == ""
    assert not outcome.changed
    assert session.pending == Selection(108, 138, 0)
    assert session.pending.is_complete


def test_the_plot_of_the_first_click_counts(session):
    session.click(SACCADE[0], 1)
    session.click(SACCADE[1], 2)
    assert session.pending.axis == 1


def test_end_on_the_start_sample_is_refused(session):
    session.click(SACCADE[0], 0)
    outcome = session.click(SACCADE[0] + 0.001, 0)
    assert "same sample" in outcome.message
    assert session.pending == Selection(108, None, 0)  # still waiting for the end


def test_a_third_click_starts_a_new_selection(session):
    session.click(SACCADE[0], 0)
    session.click(SACCADE[1], 0)
    session.click(0.5, 1)
    assert session.pending == Selection(60, None, 1)


def test_cancel_and_preview(session):
    assert session.cancel_selection().message == ""
    session.click(SACCADE[0], 0)
    assert session.preview() is None  # one click is not a selection yet
    session.click(SACCADE[1], 0)
    preview = session.preview()
    assert preview.type == "Selection"
    assert preview.duration == pytest.approx(0.25)
    assert session.events == ()  # looking does not label
    assert session.cancel_selection().message == "Selection cancelled."
    assert session.pending is None


def test_the_selection_survives_going_to_another_window(session):
    session.click(1.9, 0)
    session.next_window()
    session.click(2.1, 0)  # in window 2; the pause comes later, at 6 s
    assert session.pending == Selection(228, 252, 0)


def test_impossible_selections_are_refused(session):
    with pytest.raises(ValueError):
        session.select(10, 3)
    with pytest.raises(ValueError):
        session.select(N_SAMPLES, 0)
    with pytest.raises(ValueError):
        session.select(-1, 0)


# ------------------------------------------------------------------ labelling
def test_labelling_needs_a_finished_selection(session):
    assert session.label("Saccade").message == "Select a start and an end point first."
    session.click(SACCADE[0], 0)
    outcome = session.label("Saccade")
    assert outcome.message == "Select a start and an end point first."
    assert not outcome.changed
    assert session.events == ()
    assert session.revision == 0


def test_a_label_is_measured_and_stored(session, recording, kinematics):
    outcome = label(session, "Saccade", *SACCADE)
    assert outcome.message == "Saccade saved."
    assert outcome.changed
    (event,) = session.events
    assert outcome.event == event
    assert event == measure_event(
        recording, kinematics, 108, 138, 0, "Saccade", 1, "2026-12-02T09:30:00"
    )
    assert session.pending is None  # a selection is labelled once
    assert session.revision == 1
    assert session.review_status is ReviewStatus.IN_PROGRESS
    assert session.counts()["Saccade"] == 1


def test_the_window_on_screen_is_stored_with_the_label(session):
    session.go_to(2)
    label(session, "Fixation", 4.5, 5.0)
    assert session.events[0].window == 3


def test_an_unknown_event_type_is_a_programming_error(session):
    with pytest.raises(ValueError, match="Blink"):
        session.label("Blink")


def test_the_same_samples_are_relabelled_not_stored_twice(session):
    label(session, "Saccade", *SACCADE)
    label(session, "Fixation", 0.2, 0.6)
    outcome = label(session, "Smooth", *SACCADE)
    assert outcome.message == "Relabelled Saccade as Smooth."
    assert [event.type for event in session.events] == ["Smooth", "Fixation"]
    counts = session.counts()
    assert (counts["Smooth"], counts["Fixation"], counts["Saccade"]) == (1, 1, 0)


def test_labels_over_invalid_data_are_kept_with_missing_numbers(session):
    session.go_to(2)
    session.select(500, 0)
    session.select(515, 0)
    session.label("Noise")
    assert math.isnan(session.events[0].amp_2d)


# ----------------------------------------------------------------------- undo
def test_undo_clears_the_selection_first_then_removes_labels(session):
    label(session, "Saccade", *SACCADE)
    label(session, "Fixation", 0.2, 0.6)
    session.click(1.5, 0)

    first = session.undo()
    assert first.message == "Selection cleared."
    assert not first.changed
    assert len(session.events) == 2

    second = session.undo()
    assert second.message == "Removed Fixation at 0.200 s (window 1)."
    assert second.changed
    assert [event.type for event in session.events] == ["Saccade"]

    session.undo()
    assert session.events == ()
    assert session.review_status is ReviewStatus.NOT_STARTED
    last = session.undo()
    assert last.message == "Nothing to undo."
    assert not last.changed
    assert session.revision == 4  # two labels, two removals


# ----------------------------------------------------------------- navigation
def test_next_and_back_stop_at_both_ends(session):
    assert session.previous_window() == 0
    for expected in (1, 2, 3, 4, 5, 5, 5):
        assert session.next_window() == expected
    assert not session.has_next
    assert session.has_previous
    assert session.window_bounds == (1200, N_SAMPLES)
    assert session.go_to(-3) == 0
    assert session.go_to(999) == 5
    assert session.revision == 0  # looking around is not a change to save


def test_events_overlapping_a_window(session):
    session.select(230, 0)
    session.select(250, 0)  # crosses from window 1 into window 2
    session.label("Smooth")
    label(session, "Saccade", *SACCADE)
    in_first = session.events_overlapping(*session.layout.bounds(0))
    in_second = session.events_overlapping(*session.layout.bounds(1))
    assert [event.type for event in in_first] == ["Smooth", "Saccade"]
    assert [event.type for event in in_second] == ["Smooth"]
    assert session.events_overlapping(*session.layout.bounds(2)) == ()


# --------------------------------------------------------------- review status
def test_review_status_follows_the_labels_and_the_mark(session):
    outcome = session.set_reviewed(True)  # nothing to label is a valid result
    assert outcome.message == "Recording marked as reviewed."
    assert outcome.changed
    assert session.review_status is ReviewStatus.REVIEWED
    assert not session.set_reviewed(True).changed

    outcome = label(session, "Saccade", *SACCADE)  # the labels changed after the mark
    assert outcome.message == "Saccade saved. The recording is no longer marked as reviewed."
    assert session.review_status is ReviewStatus.IN_PROGRESS

    session.set_reviewed(True)
    outcome = session.undo()
    assert outcome.message.endswith("no longer marked as reviewed.")
    assert session.review_status is ReviewStatus.NOT_STARTED

    session.set_reviewed(True)
    assert session.set_reviewed(False).message == "Review mark removed."
    assert not session.reviewed
    assert not session.set_reviewed(False).changed


def test_review_status_text_is_what_reports_show():
    assert [str(status) for status in ReviewStatus] == ["Not started", "In progress", "Reviewed"]


# -------------------------------------------------------------------- restore
STORED = (
    Label("Saccade", 108, 138, 0, window=1, labelled_at="2026-11-30T16:00:00"),
    Label("Fixation", 600, 700, 1, window=3, labelled_at=None),
)


def test_restore_measures_the_labels_again(session, recording, kinematics):
    label(session, "Noise", 0.2, 0.3)
    session.click(1.0, 0)
    before = session.revision
    session.restore(STORED, start_sample=600, reviewed=True)
    assert session.events == (
        measure_event(recording, kinematics, 108, 138, 0, "Saccade", 1, "2026-11-30T16:00:00"),
        measure_event(recording, kinematics, 600, 700, 1, "Fixation", 3),
    )
    assert session.pending is None
    assert session.window == 2  # sample 600 is in the third window
    assert session.review_status is ReviewStatus.REVIEWED
    assert session.revision == before + 1


def test_restore_can_work_out_the_windows_again(recording, kinematics, settings):
    half = dataclasses.replace(settings, window_seconds=1.0)  # 120 samples per window
    session = Session(recording, kinematics, half)
    session.restore(STORED, start_sample=480, keep_windows=False)
    assert [event.window for event in session.events] == [1, 6]
    assert session.window == 4
    session.restore([Label("OKN", 250, 300, 0)])  # no window stored at all
    assert session.events[0].window == 3
    assert session.window == 4  # no jump asked for


def test_restore_keeps_types_that_left_the_settings(session):
    session.restore([Label("Blink", 10, 30, 0, window=1)])
    assert session.counts()["Blink"] == 1
    assert next(iter(session.counts())) == "Saccade"  # the settings' types come first


def test_restore_changes_nothing_if_a_label_does_not_fit(session):
    label(session, "Saccade", *SACCADE)
    before = session.events
    with pytest.raises(DataError, match="Label 2 does not fit this recording"):
        session.restore([STORED[0], Label("Smooth", 10, N_SAMPLES + 5, 0, window=1)])
    assert session.events == before
    assert session.window == 0
