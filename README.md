# Eye Event Labeler

Hand-label eye-movement events (saccade, smooth pursuit, fixation, OKN, noise) on
Tobii gaze recordings, and measure each one from the data.

It is the Python version of the MATLAB "eye event selection" GUI (V12). Same
workflow, same settings, same numbers: the engine is tested against MATLAB V12
output and agrees to rounding error.

![The labelling window: three plots with labelled events, and the panel with the event buttons](docs/labelling-window.png)

(The picture shows a made-up recording.)

## Status

| Part | State |
| --- | --- |
| Settings file | done |
| Reading recordings, filtering, velocity, event measurements | done, matches MATLAB V12 |
| Sessions: autosave, continue, undo, review status | done |
| Import of label files made with the MATLAB GUI (V10, V11, V12) | done |
| Labelling window | done |
| Analysis plots: one event close up, peak speed against amplitude | done, matches MATLAB V12 |
| Recording and event tables for reporting | done |
| Packaging and user guide | next |
| Power BI dashboard over all recordings | planned |

## Requirements

- Windows, Python 3.11 or newer
- [uv](https://docs.astral.sh/uv/) to create the environment

## Setup

The project folder can live on a synced drive. The Python environment should
not, so point uv at a local folder once per terminal:

```powershell
$env:UV_PROJECT_ENVIRONMENT = "$env:USERPROFILE\.venvs\eye-event-labeler"
```

```powershell
uv sync
```

## Use

Copy `eyelabel.example.toml` to `eyelabel.toml` and set the subject and the
recording file. Then:

```powershell
uv run eyelabel
```

opens the labelling window on that recording. Without a settings file the
window opens empty; choose a recording with File > Open recording.

### Labelling

The window shows the recording one window at a time (2 s unless the settings
say otherwise): horizontal position, vertical position and pupil size, with the
gaze speed in red on the right axis of the two position plots.

1. Click the start of an event in any of the three plots, then its end (either
   order). Only the time of a click is used, snapped to the nearest sample. The
   panel on the right shows the numbers of the selection at once.
2. Press an event button, or its number key.

A start point survives going to another window, so an event can cross a window
edge. Labelling the same two samples again changes the type. Labels are saved
after every change; the status bar shows the time of the last save.

| Key | Action |
| --- | --- |
| 1 to 9 | label the selection |
| Right / Left | next / previous window |
| Home / End | first / last window |
| Ctrl+G | go to a window |
| Esc or right-click | cancel the selection |
| Ctrl+Z | clear the selection, or else remove the last label |
| Ctrl+L | continue from the last saved session |
| Ctrl+R | mark the recording as reviewed |
| Ctrl+P | plot the selection, or else the last label, close up |
| Ctrl+M | plot peak speed against amplitude for one event type |
| Ctrl+E | export the recording and event tables |
| Ctrl+O | open another recording |
| F1 | help |

File > Import MATLAB labels reads a label file made with the MATLAB GUI (see
below). File > Show results folder opens the folder with the session files.

### Analysis plots

**Plot event** (Ctrl+P) shows the selection, or else the last label, close up:
the trace of the plot it was selected on, the 2D speed on the right axis, the
peak speed and the mid point of the event. While it is open it follows the
selection.

![One saccade close up: position and 2D speed](docs/event-close-up.png)

**Analysis > Peak speed vs amplitude** (Ctrl+M) plots the peak 2D speed of
every event of one type against its 2D amplitude, with a fitted straight line.
Events whose distance from the line is an outlier (more than 3 scaled MAD from
the median distance) are drawn hollow and left out of the line. Events over
invalid data have no amplitude or speed; the line under the plot says how many
were not shown.

![Peak speed against amplitude for the saccades, with the fitted line](docs/peak-speed-vs-amplitude.png)

Both windows have a **Save picture** button (PNG, twice the screen resolution).
The second plot can also be made from a saved session, without opening the
recording:

```powershell
uv run eyelabel plot --type Saccade
```

### Other commands

```powershell
uv run eyelabel info
```

prints a summary of the recording (trials, samples, sampling rate, share of
invalid gaze, number of windows).

```powershell
uv run eyelabel sessions
```

lists the saved sessions of the subject: when each was saved, how many labels
it holds, its review status and the window it was on.

### Labels made with the MATLAB GUI

```powershell
uv run eyelabel import-matlab old_labels.mat
```

reads a label file written by the MATLAB GUI (V10, V11 or V12) and saves its
labels as a session, so the work continues from there. The old file is only
read. From each old label the type, the two samples and the plot are kept;
every number is measured again from the recording. The command prints what it
did with each label:

- the labels must belong to the recording in the settings (the time axis is
  compared), otherwise nothing is imported;
- a label saved twice is kept once;
- a selection made right to left is put in order;
- the same samples in two lists keep the first type, and the conflict is listed;
- a label that cannot be used (one sample, outside the recording) is left out,
  with the reason.

## Tables for reporting

**Export tables** (Ctrl+E, or the command below) writes two files into the
results folder, for all recordings in it:

```powershell
uv run eyelabel export
```

| File | One row per | Linked by |
| --- | --- | --- |
| `recordings.csv` | recording | `recording_id` (unique) |
| `events.csv` | labelled event | `recording_id` |

`recording_id` is the subject id and the eye, for example `Sub02_left`. For
each recording the newest session file counts, the one "Continue last session"
would load; `recordings.csv` names the file that was used. A recording appears
once it has a saved session. The tables are made from the session files alone,
so the recordings do not have to be on the computer.

`recordings.csv`:

| Column | Meaning |
| --- | --- |
| `recording_id` | subject id and eye |
| `subject_id`, `eye`, `recording_file` | which recording |
| `sampling_rate_hz`, `trial_count` | |
| `duration_s` | first to last sample |
| `valid_duration_s`, `valid_duration_min` | time with a valid gaze position: the denominator for event rates |
| `event_count` | number of labels |
| `review_status` | Not started, In progress or Reviewed |
| `session_file`, `saved_at`, `app_version` | where the row comes from |

`events.csv`:

| Column | Meaning |
| --- | --- |
| `recording_id`, `event_number` | which recording; position in the order of labelling |
| `event_type` | Saccade, Smooth, ... |
| `plot` | plot the event was selected on: x, y or pupil |
| `start_time_s`, `end_time_s`, `duration_ms` | |
| `amplitude_2d_deg`, `amplitude_x_deg`, `amplitude_y_deg` | end minus start |
| `amplitude_on_plot`, `mean_velocity_on_plot` | on the selected plot (deg and deg/s, or pupil units) |
| `peak_speed_2d_deg_s`, `peak_acceleration_2d_deg_s2` | |
| `peak_speed_on_axis_deg_s`, `peak_acceleration_on_axis_deg_s2` | on the selected gaze axis; empty for the pupil plot |
| `start_index`, `end_index` | samples, counted from 0; `end_index` is the last sample |
| `window`, `labelled_at` | window on screen and time when it was labelled |

The files are comma-separated, UTF-8 with a byte order mark, with a point as
decimal sign and 6 decimals. A number that could not be measured (an event over
invalid data) is an empty cell. If a file is open in Excel it cannot be
replaced: close it there and export again.

## Session files

Labels are saved automatically after every change, one file per launch:

```
<results root>/<subject id>/tmpResults/Session_<launch time>.json
```

A session file holds the labels with their numbers, the window that was on
screen, the review status, the settings used and a few facts about the
recording (length, valid recording time). It does not hold the recording, so
it stays small (about 200 kB for 300 labels). It is plain JSON: sample indices
count from 0, `end_index` is the last sample of an event, and a number that
could not be measured is `null`.

When a session is continued, only the labels are taken from the file. Their
numbers are measured again, so they always match the current settings.

The review status of a recording is one of:

| Status | Meaning |
| --- | --- |
| Not started | no labels yet |
| In progress | has labels |
| Reviewed | marked as finished by the person labelling; a later change to the labels removes the mark |

## Tests

```powershell
uv run pytest
```

```powershell
uv run ruff check
```

`tests/test_matlab_parity.py` compares the engine with MATLAB V12 results stored
in `tests/data/matlab_v12_reference.mat`. That file holds a made-up recording,
no participant data. To rebuild it, run `tools/make_matlab_reference.m` in
MATLAB.

`tests/test_legacy.py` imports two label files written by MATLAB on that
recording: one as V11 saved them (with GUI handles, and the mistakes V11
allowed), one autosaved by V12. To rebuild them, run
`tools/make_legacy_fixtures.m` in MATLAB.

`tests/test_analysis.py` compares the fitted line of the peak speed against
amplitude plot, and which events are left out of it, with MATLAB V12 on eight
sets of made-up events (`tests/data/matlab_v12_main_sequence.mat`, rebuilt by
`tools/make_analysis_reference.m`).

`tests/test_gui_window.py` and `tests/test_gui_charts.py` drive the real
windows (mouse clicks, keys, menus) without a screen, so the tests also run on
a machine with no display.

## Layout

```
src/eyelabel/
    settings.py     all adjustable values, read from eyelabel.toml
    recording.py    read a .mat recording, join the trials
    kinematics.py   filter, degrees, velocity, acceleration
    events.py       one labelled event and its measurements
    windowing.py    how the recording is cut into windows
    session.py      the labelling rules: select, label, undo, navigate, review status
    storage.py      session files: autosave, read, continue
    analysis.py     the numbers behind the analysis plots
    export.py       the recording and event tables for reporting
    legacy.py       import of label files made with the MATLAB GUI
    matfile.py      reading .mat files
    cli.py          the eyelabel command
    gui/            the labelling window (the only part that needs Qt)
        app.py          start the window
        main_window.py  menus, keys, status bar, opening and saving
        plots.py        the three plots, labels and selection
        charts.py       the analysis plots, each in its own window
        side_panel.py   event buttons, measurements, navigation, counts
        dialogs.py      the Open recording dialog
        text.py         the words and numbers shown
        theme.py        colours and look
tests/              unit tests, window tests and the MATLAB parity tests
tools/              MATLAB scripts that write the test reference files
```

## Data

Recordings, results and exported tables are never committed (see `.gitignore`).
