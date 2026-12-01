from __future__ import annotations

import dataclasses

import pytest

from eyelabel.windowing import WindowLayout, _round_half_up

from .conftest import N_SAMPLES, SAMPLING_RATE


def test_two_second_windows(settings):
    layout = WindowLayout.from_settings(N_SAMPLES, SAMPLING_RATE, settings)
    assert (layout.samples_per_window, layout.step, layout.count) == (240, 240, 6)
    assert layout.bounds(0) == (0, 240)
    assert layout.bounds(5) == (1200, 1440)


def test_overlapping_windows_cover_the_whole_recording(settings):
    overlapping = dataclasses.replace(settings, window_overlap_seconds=0.25)
    layout = WindowLayout.from_settings(N_SAMPLES, SAMPLING_RATE, overlapping)
    assert (layout.samples_per_window, layout.step, layout.count) == (240, 210, 7)
    assert layout.bounds(1) == (210, 450)  # shares 30 samples with window 0
    assert layout.bounds(layout.count - 1)[1] == N_SAMPLES


def test_last_window_may_be_shorter(settings):
    layout = WindowLayout.from_settings(500, SAMPLING_RATE, settings)
    assert layout.count == 3
    assert layout.bounds(2) == (480, 500)


def test_recording_shorter_than_a_window(settings):
    layout = WindowLayout.from_settings(50, SAMPLING_RATE, settings)
    assert layout.count == 1
    assert layout.bounds(0) == (0, 50)


def test_clamp_and_lookup(settings):
    layout = WindowLayout.from_settings(N_SAMPLES, SAMPLING_RATE, settings)
    assert layout.clamp(-3) == 0
    assert layout.clamp(99) == 5
    assert layout.window_starting_at_or_before(0) == 0
    assert layout.window_starting_at_or_before(239) == 0
    assert layout.window_starting_at_or_before(240) == 1
    assert layout.window_starting_at_or_before(10**6) == 5
    with pytest.raises(IndexError):
        layout.bounds(6)


def test_rounding_matches_matlab():
    assert _round_half_up(2.5) == 3  # Python's round(2.5) is 2
    assert _round_half_up(3.5) == 4
    assert _round_half_up(2.4999) == 2
    assert _round_half_up(0.49999999999999994) == 0
