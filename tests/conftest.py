"""Shared test data.

``make_synthetic_trials`` builds the same made-up recording as V12's
``selfTest_v12.m``: 5 trials of 3 s at 120 Hz, one saccade from 1.00 to
1.05 s (x 0.40 -> 0.55, y 0.50 -> 0.60), 21 invalid samples and a 0.5 s pause.
Because the saccade is known exactly, the expected numbers are known too.
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

# The window tests draw without a screen. Must be set before Qt is first loaded.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest

from eyelabel.kinematics import Kinematics, compute_kinematics
from eyelabel.recording import Recording, build_recording
from eyelabel.session import Session
from eyelabel.settings import Settings

DATA_DIR = Path(__file__).parent / "data"
REFERENCE_FILE = DATA_DIR / "matlab_v12_reference.mat"  # made-up recording, variable CM
V11_LABELS_FILE = DATA_DIR / "v11_labels_example.mat"  # labels on its first 4 trials
V12_SESSION_FILE = DATA_DIR / "v12_session_example.mat"  # labels on its first 5 trials
PROJECT_DIR = Path(__file__).parent.parent
FIXED_TIME = datetime(2026, 12, 2, 9, 30, 0)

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
def settings(tmp_path: Path) -> Settings:
    # results go to a temporary folder, never into the project
    return Settings(subject_id="SelfTest", results_root=tmp_path / "Results")


@pytest.fixture
def trials() -> list[np.ndarray]:
    return make_synthetic_trials()


@pytest.fixture
def recording(trials: list[np.ndarray], settings: Settings) -> Recording:
    return build_recording(trials, settings)


@pytest.fixture
def kinematics(recording: Recording, settings: Settings) -> Kinematics:
    return compute_kinematics(recording, settings)


@pytest.fixture
def session(recording: Recording, kinematics: Kinematics, settings: Settings) -> Session:
    """An empty session on the made-up recording: 6 windows of 240 samples."""
    return Session(recording, kinematics, settings, clock=lambda: FIXED_TIME)


@pytest.fixture
def reference_settings(tmp_path: Path) -> Settings:
    """Settings for the recording the two old label files were made on."""
    return Settings(
        subject_id="Reference",
        data_file=REFERENCE_FILE,
        data_variable="CM",
        results_root=tmp_path / "Results",
    )


@pytest.fixture
def reference_session(reference_settings: Settings) -> Session:
    return Session.from_settings(reference_settings)


@pytest.fixture(scope="session")
def qapp():
    """The one QApplication of the test run (Qt allows only one per process)."""
    from eyelabel.gui.app import create_application

    return create_application()


@pytest.fixture
def tidy_windows(qapp):
    """Afterwards, close and remove every window the test opened."""
    from .gui_support import remove_own_windows

    yield
    remove_own_windows(qapp)


@pytest.fixture
def empty_window(qapp, tidy_windows):
    """The labelling window with nothing open; its dialogs are recorded, not shown."""
    from .gui_support import Window

    window = Window()
    window.resize(1300, 820)
    window.show()
    qapp.processEvents()
    return window


@pytest.fixture
def window(empty_window, reference_settings, qapp):
    """The window with the made-up reference recording open (7 windows of 2 s)."""
    assert empty_window.open_session(reference_settings)
    qapp.processEvents()
    return empty_window
