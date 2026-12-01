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
| Sessions (autosave, load, undo), V11 importer | next |
| Labelling window | planned |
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

## Layout

```
src/eyelabel/
    settings.py     all adjustable values, read from eyelabel.toml
    recording.py    read a .mat recording, join the trials
    kinematics.py   filter, degrees, velocity, acceleration
    events.py       one labelled event and its measurements
    windowing.py    how the recording is cut into windows
    cli.py          the eyelabel command
tests/              unit tests and the MATLAB parity test
tools/              script that writes the MATLAB reference file
```

## Data

Recordings and results are never committed (see `.gitignore`).
