# Eye Event Labeler

Hand-label eye-movement events (saccade, smooth pursuit, fixation, OKN, noise) on
Tobii gaze recordings, and measure each one from the data.

It is the Python version of the MATLAB "eye event selection" GUI (V12). Same
workflow, same settings, same numbers: the engine is tested against MATLAB V12
output and agrees to rounding error.

## Status

| Part | State |
| --- | --- |
| Settings file | done |
| Reading recordings, filtering, velocity, event measurements | done, matches MATLAB V12 |
| Sessions: autosave, continue, undo, review status | done |
| Import of label files made with the MATLAB GUI (V10, V11, V12) | done |
| Labelling window | next |
| Event and recording tables for reporting | planned |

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
    legacy.py       import of label files made with the MATLAB GUI
    matfile.py      reading .mat files
    cli.py          the eyelabel command
tests/              unit tests and the MATLAB parity tests
tools/              MATLAB scripts that write the test reference files
```

## Data

Recordings and results are never committed (see `.gitignore`).
