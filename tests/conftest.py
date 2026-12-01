"""Shared test data.

``make_synthetic_trials`` builds the same made-up recording as V12's
``selfTest_v12.m``: 5 trials of 3 s at 120 Hz, one saccade from 1.00 to
1.05 s (x 0.40 -> 0.55, y 0.50 -> 0.60), 21 invalid samples and a 0.5 s pause.
Because the saccade is known exactly, the expected numbers are known too.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from eyelabel.kinematics import Kinematics, compute_kinematics
from eyelabel.recording import Recording, build_recording
from eyelabel.settings import Settings

DATA_DIR = Path(__file__).parent / "data"
REFERENCE_FILE = DATA_DIR / "matlab_v12_reference.mat"
PROJECT_DIR = Path(__file__).parent.parent

SAMPLING_RATE = 120.0
SAMPLES_PER_TRIAL = 360
N_TRIALS = 5
N_SAMPLES = (N_TRIALS - 1) * SAMPLES_PER_TRIAL  # the last trial is dropped
INVALID = slice(499, 520)  # 21 samples
N_INVALID = 21


def make_synthetic_trials() -> list[np.ndarray]:
    n = N_TRIALS * SAMPLES_PER_TRIAL
    k = np.arange(n)
    t = k / SAMPLING_RATE
    t[k >= 2 * SAMPLES_PER_TRIAL] += 0.5  # pause before trial 3

    tau = np.clip((t - 1.0) / 0.05, 0.0, 1.0)
    profile = 10 * tau**3 - 15 * tau**4 + 6 * tau**5
    x = 0.40 + 0.15 * profile
    y = 0.50 + 0.10 * profile
    pupil = 3 + 0.1 * np.sin(2 * np.pi * 0.5 * t)
    x[INVALID] = y[INVALID] = pupil[INVALID] = -1

    trials = []
    for trial in range(N_TRIALS):
        rows = slice(trial * SAMPLES_PER_TRIAL, (trial + 1) * SAMPLES_PER_TRIAL)
        gaze = np.zeros((9, SAMPLES_PER_TRIAL))
        gaze[0], gaze[1], gaze[2] = x[rows], y[rows], pupil[rows]
        gaze[4], gaze[5], gaze[6] = x[rows] + 0.01, y[rows], pupil[rows]
        gaze[8] = 5e9 + t[rows] * 1e6  # microseconds
        trials.append(gaze)
    return trials


def expected_amplitudes(settings: Settings) -> tuple[float, float]:
    """Amplitude of the made-up saccade in x and y, degrees (exact conversion)."""
    w, h, d = (
        settings.monitor_width_cm,
        settings.monitor_height_cm,
        settings.eye_monitor_distance_cm,
    )
    amp_x = np.degrees(np.arctan((0.55 - 0.5) * w / d) - np.arctan((0.40 - 0.5) * w / d))
    amp_y = np.degrees(np.arctan((0.60 - 0.5) * h / d) - np.arctan((0.50 - 0.5) * h / d))
    return float(amp_x), float(amp_y)


@pytest.fixture
def settings() -> Settings:
    return Settings(subject_id="SelfTest")


@pytest.fixture
def trials() -> list[np.ndarray]:
    return make_synthetic_trials()


@pytest.fixture
def recording(trials: list[np.ndarray], settings: Settings) -> Recording:
    return build_recording(trials, settings)


@pytest.fixture
def kinematics(recording: Recording, settings: Settings) -> Kinematics:
    return compute_kinematics(recording, settings)
