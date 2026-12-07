"""Write the made-up tables behind the Power BI dashboard.

usage: python tools/make_demo_data.py <folder>

Makes 12 made-up recordings, labels their events the way a person would (two
clicks, a type, now and then a recording marked as reviewed), saves the
sessions and exports them with the program's own export. ``recordings.csv``
and ``events.csv`` go into ``<folder>``; the session files are made in a
temporary folder and thrown away.

No participant data is involved: every gaze sample is made here, from a fixed
random seed, so the tables come out the same on every run.

What a recording holds, trial by trial: fixations, saccades whose duration and
peak speed follow the main sequence, smooth pursuit, optokinetic nystagmus
(OKN) and blinks. Each subject has its own mix of these and its own saccade
speed, so the recordings differ the way real ones do.
"""

from __future__ import annotations

import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

from eyelabel.export import build_tables, latest_sessions, write_tables
from eyelabel.kinematics import compute_kinematics
from eyelabel.recording import EYE_ROWS, TIME_ROW, build_recording
from eyelabel.session import Session
from eyelabel.settings import Settings
from eyelabel.storage import SessionStore

SEED = 20261206
SAMPLING_RATE = 250.0  # Hz
TRIAL_SECONDS = 40.0
N_TRIALS = 8  # on average; the last one is dropped, as in the real study (drop_last_trials = 1)
PAUSE_SECONDS = 1.5  # between trials
NOISE_DEG = 0.03  # measurement noise of a gaze sample
FIRST_DAY = datetime(2026, 11, 2, 9, 0, 0)

# the screen of the default settings
WIDTH_CM, HEIGHT_CM, DISTANCE_CM = 54.0, 30.0, 58.0
X_LIMIT_DEG, Y_LIMIT_DEG = 16.0, 9.0  # stay well inside the screen


@dataclass(frozen=True)
class Subject:
    """One made-up recording: who, which eye, and how far the labelling got."""

    subject_id: str
    eye: str
    status: str  # "Reviewed", "In progress" or "Not started"
    mix: dict[str, float]  # how often each kind of segment comes up
    speed_gain: float  # saccades of this subject are this much faster than the mean
    labelled_share: float = 1.0  # share of the recording labelled so far


BASE_MIX = {"fixation": 0.42, "saccade": 0.38, "pursuit": 0.10, "okn": 0.05, "blink": 0.05}

SUBJECTS = (
    Subject("Demo01", "left", "Reviewed", BASE_MIX, 1.00),
    Subject("Demo02", "left", "Reviewed", {**BASE_MIX, "pursuit": 0.18}, 1.08),
    Subject("Demo03", "right", "Reviewed", BASE_MIX, 0.93),
    Subject("Demo04", "left", "Reviewed", {**BASE_MIX, "okn": 0.12}, 1.04),
    Subject("Demo05", "left", "Reviewed", {**BASE_MIX, "blink": 0.09}, 0.88),
    Subject("Demo06", "right", "Reviewed", BASE_MIX, 1.12),
    Subject("Demo07", "left", "Reviewed", {**BASE_MIX, "pursuit": 0.16, "okn": 0.09}, 0.97),
    Subject("Demo08", "left", "Reviewed", BASE_MIX, 1.02),
    Subject("Demo09", "left", "In progress", BASE_MIX, 0.95, labelled_share=0.6),
    Subject("Demo10", "right", "In progress", {**BASE_MIX, "blink": 0.08}, 1.06, 0.35),
    Subject("Demo11", "left", "In progress", BASE_MIX, 0.91, labelled_share=0.15),
    Subject("Demo12", "left", "Not started", BASE_MIX, 1.00, labelled_share=0.0),
)

# what the person labelling does with each kind of segment: the type given,
# and the chance that they label it at all (fixations are only sampled)
LABELS = {
    "saccade": ("Saccade", 0.9),
    "fixation": ("Fixation", 0.25),
    "pursuit": ("Smooth", 0.95),
    "okn": ("OKN", 1.0),
    "blink": ("Noise", 0.9),
}


@dataclass(frozen=True)
class Segment:
    kind: str
    first: int  # sample index in the joined recording
    last: int  # inclusive


# ----------------------------------------------------------------- the gaze
def min_jerk(n: int) -> np.ndarray:
    """Position profile of a saccade, 0 -> 1 over ``n`` samples."""
    tau = np.linspace(0.0, 1.0, n)
    return 10 * tau**3 - 15 * tau**4 + 6 * tau**5


def saccade_target(rng: np.random.Generator, x: float, y: float) -> tuple[float, float]:
    """End point of a saccade from (x, y): amplitude from a skewed distribution,
    direction mostly horizontal, as on a screen task."""
    for _ in range(50):
        amplitude = float(np.clip(rng.lognormal(np.log(6.0), 0.55), 0.8, 22.0))
        angle = rng.normal(0.0, 0.5) + (np.pi if rng.random() < 0.5 else 0.0)
        tx, ty = x + amplitude * np.cos(angle), y + amplitude * np.sin(angle)
        if abs(tx) < X_LIMIT_DEG and abs(ty) < Y_LIMIT_DEG:
            return tx, ty
    return 0.0, 0.0  # back to the middle


def make_trial(
    rng: np.random.Generator, subject: Subject, offset: int
) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[Segment]]:
    """Gaze (deg), pupil and segments of one trial. ``offset`` is the index of
    its first sample in the joined recording."""
    n = int(TRIAL_SECONDS * SAMPLING_RATE)
    x, y = np.zeros(n), np.zeros(n)
    valid = np.ones(n, dtype=bool)
    segments: list[Segment] = []
    kinds = list(subject.mix)
    weights = np.array([subject.mix[k] for k in kinds]) / sum(subject.mix.values())

    i, px, py = 0, float(rng.uniform(-4, 4)), float(rng.uniform(-2, 2))
    previous = "saccade"
    while i < n:
        kind = str(rng.choice(kinds, p=weights))
        if kind == previous and kind != "fixation":
            kind = "fixation"  # two saccades in a row have a fixation between them
        if kind == "fixation":
            length = int(rng.uniform(0.18, 0.7) * SAMPLING_RATE)
            drift = np.cumsum(rng.normal(0, 0.01, (2, length)), axis=1)
            seg_x, seg_y = px + drift[0], py + drift[1]
        elif kind == "saccade":
            tx, ty = saccade_target(rng, px, py)
            amplitude = float(np.hypot(tx - px, ty - py))
            duration = (2.2 * amplitude + 21.0) / 1000 / subject.speed_gain
            length = max(4, round(duration * rng.normal(1.0, 0.07) * SAMPLING_RATE))
            p = min_jerk(length)
            seg_x, seg_y = px + (tx - px) * p, py + (ty - py) * p
        elif kind == "pursuit":
            length = int(rng.uniform(0.6, 1.6) * SAMPLING_RATE)
            speed = rng.uniform(6.0, 18.0)  # deg/s
            direction = -np.sign(px) if px else 1.0
            path = np.arange(length) / SAMPLING_RATE * speed * direction
            seg_x = np.clip(px + path, -X_LIMIT_DEG, X_LIMIT_DEG)
            seg_y = py + np.cumsum(rng.normal(0, 0.01, length))
        elif kind == "okn":
            length = int(rng.uniform(1.5, 3.0) * SAMPLING_RATE)
            slow_speed = rng.uniform(8.0, 16.0)
            beat = int(rng.uniform(0.25, 0.45) * SAMPLING_RATE)
            fast = 6
            k = np.arange(length) % (beat + fast)
            slow_part = np.minimum(k, beat) / SAMPLING_RATE * slow_speed
            reset = np.where(k > beat, (k - beat) / fast, 0.0)
            sweep = beat / SAMPLING_RATE * slow_speed
            seg_x = px - sweep / 2 + slow_part - sweep * reset
            seg_y = py + np.cumsum(rng.normal(0, 0.01, length))
        else:  # blink: the tracker loses the eye, with a jolt either side
            length = int(rng.uniform(0.12, 0.3) * SAMPLING_RATE)
            seg_x = np.full(length, px) + rng.normal(0, 1.5, length)
            seg_y = np.full(length, py) - np.linspace(0, 4, length)
        length = min(length, n - i)
        x[i : i + length], y[i : i + length] = seg_x[:length], seg_y[:length]
        if kind == "blink":
            valid[i + 3 : i + length - 3] = False
        if length > 3:
            segments.append(Segment(kind, offset + i, offset + i + length - 1))
        if kind != "blink":
            px, py = float(x[i + length - 1]), float(y[i + length - 1])
        i += length
        previous = kind

    x += rng.normal(0, NOISE_DEG, n)
    y += rng.normal(0, NOISE_DEG, n)
    t = np.arange(n) / SAMPLING_RATE
    pupil = 3.2 + 0.15 * np.sin(2 * np.pi * 0.2 * t + rng.uniform(0, 6)) + rng.normal(0, 0.01, n)
    x[~valid] = y[~valid] = pupil[~valid] = np.nan
    return x, y, pupil, segments


def to_screen(x_deg: np.ndarray, y_deg: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Degrees from the screen middle -> Tobii's 0..1 screen coordinates."""
    sx = 0.5 + DISTANCE_CM * np.tan(np.radians(x_deg)) / WIDTH_CM
    sy = 0.5 + DISTANCE_CM * np.tan(np.radians(y_deg)) / HEIGHT_CM
    return sx, sy


def make_recording(rng: np.random.Generator, subject: Subject):
    """Trials in the layout of a Tobii ``.mat`` file, and the segments of the
    trials that are kept."""
    trials, segments = [], []
    n = int(TRIAL_SECONDS * SAMPLING_RATE)
    n_trials = int(rng.integers(N_TRIALS - 2, N_TRIALS + 3))  # sessions differ in length
    start_us = 4.2e9 + rng.uniform(0, 1e9)
    for number in range(n_trials):
        x, y, pupil, trial_segments = make_trial(rng, subject, number * n)
        sx, sy = to_screen(x, y)
        gaze = np.zeros((TIME_ROW + 1, n))
        rows = EYE_ROWS[subject.eye]
        gaze[rows[0]] = np.nan_to_num(sx, nan=-1.0)
        gaze[rows[1]] = np.nan_to_num(sy, nan=-1.0)
        gaze[rows[2]] = np.nan_to_num(pupil, nan=-1.0)
        t0 = start_us + number * (TRIAL_SECONDS + PAUSE_SECONDS) * 1e6
        gaze[TIME_ROW] = t0 + np.arange(n) / SAMPLING_RATE * 1e6
        trials.append(gaze)
        if number < n_trials - 1:
            segments.extend(trial_segments)
    return trials, segments


# ---------------------------------------------------------------- labelling
def label_recording(
    rng: np.random.Generator, subject: Subject, results_root: Path, day: datetime
) -> None:
    """Label the recording as a person would and save the session."""
    settings = Settings(subject_id=subject.subject_id, eye=subject.eye, results_root=results_root)
    trials, segments = make_recording(rng, subject)
    recording = build_recording(trials, settings, Path(f"CircleMaze_{subject.subject_id}.mat"))

    clock_time = [day]

    def clock() -> datetime:
        return clock_time[0]

    session = Session(recording, compute_kinematics(recording, settings), settings, clock=clock)
    stop = int(subject.labelled_share * recording.n_samples)
    for segment in segments:
        if segment.last >= stop:
            break
        event_type, chance = LABELS[segment.kind]
        if rng.random() > chance:
            continue
        # clicks land a few samples off the true start and end
        first = segment.first + int(rng.integers(-2, 3))
        last = segment.last + int(rng.integers(-2, 3))
        first = min(max(first, 0), recording.n_samples - 1)
        last = min(max(last, first + 1), recording.n_samples - 1)
        session.go_to(first // session.layout.step)
        axis = 0 if segment.kind != "blink" or rng.random() < 0.7 else 2
        session.select(first, axis)
        session.select(last, axis)
        clock_time[0] += timedelta(seconds=float(rng.uniform(3, 12)))
        session.label(event_type)
    if subject.status == "Reviewed":
        session.set_reviewed(True)

    store = SessionStore.for_settings(settings, started=day)
    store.save(session, saved_at=clock_time[0] + timedelta(seconds=5))


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__.splitlines()[2], file=sys.stderr)
        return 2
    out = Path(argv[1])
    out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(SEED)
    with tempfile.TemporaryDirectory() as tmp:
        results_root = Path(tmp) / "Results"
        for number, subject in enumerate(SUBJECTS):
            day = FIRST_DAY + timedelta(days=number // 2, hours=3 * (number % 2))
            label_recording(rng, subject, results_root, day)
        sessions, notes = latest_sessions(results_root)
        for note in notes:
            print(note, file=sys.stderr)
        paths = write_tables(build_tables(sessions), out)
    for path in paths:
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
