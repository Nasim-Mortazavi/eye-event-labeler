# Eye Event Labeler

Hand-label eye-movement events (saccade, smooth pursuit, fixation, OKN, noise) on
Tobii gaze recordings, and measure each one from the data.

It is the Python version of the MATLAB "eye event selection" GUI (V12). Same
workflow, same settings, same numbers: the engine is tested against MATLAB V12
output and agrees to rounding error.

![The labelling window: three plots with labelled events, and the panel with the event buttons](docs/labelling-window.png)

(The picture shows a made-up recording.)

## What it does

- Shows a recording one window at a time: horizontal position, vertical
  position, pupil size and gaze speed.
- Two clicks and a key label an event. Duration, amplitude, peak speed and peak
  acceleration are measured at once.
- Saves the labels after every change. A session can be continued later, and a
  recording can be marked as reviewed.
- Plots one event close up, and peak speed against amplitude for an event type.
- Writes two tables for reporting, one row per recording and one row per
  event, for all recordings of a study.
- Reads label files made with the MATLAB GUI (V10, V11, V12).

The [user guide](docs/user-guide.md) describes all of it, including the
settings file and what is different from the MATLAB GUI.

| Part | State |
| --- | --- |
| Labelling window, sessions, analysis plots, tables, MATLAB import | done |
| Start without a console, standalone Windows program, user guide | done |
| Power BI dashboard over all recordings | done |

## Start

Windows. There are three ways; they open the same window.

**From this folder.** Install [uv](https://docs.astral.sh/uv/), then
double-click `Eye Event Labeler.cmd`. The first start downloads Python and the
packages and takes a minute.

**From a terminal.** The project folder can live on a synced drive. The Python
environment should not, so point uv at a local folder once per terminal:

```powershell
$env:UV_PROJECT_ENVIRONMENT = "$env:USERPROFILE\.venvs\eye-event-labeler"
```

```powershell
uv sync
```

```powershell
uv run eyelabel
```

`uv run eyelabel-gui` opens the same window without keeping the terminal.

**As a standalone program**, for a computer without Python: see
[Standalone Windows program](#standalone-windows-program).

## Use

Copy `eyelabel.example.toml` to `eyelabel.toml` and set the subject and the
recording file; the window then opens on that recording. Without a settings
file the window opens empty: choose a recording with File > Open recording.

1. Click the start of an event in any of the three plots, then its end.
2. Press an event button, or its number key.

| Key | Action |
| --- | --- |
| 1 to 9 | label the selection |
| Right / Left | next / previous window |
| Esc or right-click | cancel the selection |
| Ctrl+Z | clear the selection, or else remove the last label |
| Ctrl+L | continue from the last saved session |
| Ctrl+R | mark the recording as reviewed |
| Ctrl+P | plot the selection, or else the last label, close up |
| Ctrl+M | plot peak speed against amplitude for one event type |
| Ctrl+E | export the recording and event tables |
| F1 | help |

Labels are saved after every change, one file per start of the program:

```
<results folder>/<subject id>/tmpResults/Session_<start time>.json
```

Commands that work without a window:

| Command | What it does |
| --- | --- |
| `uv run eyelabel info` | summary of the recording |
| `uv run eyelabel sessions` | the saved sessions of the subject |
| `uv run eyelabel export` | write the two tables for reporting |
| `uv run eyelabel plot --type Saccade` | peak speed against amplitude from a saved session |
| `uv run eyelabel import-matlab old_labels.mat` | turn a MATLAB label file into a session |

## Tables for reporting

**Export tables** (Ctrl+E, or `uv run eyelabel export`) writes two files into
the results folder, for all recordings in it:

| File | One row per | Linked by |
| --- | --- | --- |
| `recordings.csv` | recording | `recording_id` (unique) |
| `events.csv` | labelled event | `recording_id` |

`recordings.csv` has the valid recording time, the number of events and the
review status of each recording. `events.csv` has the type, the times and
every measured number of each event. The
[user guide](docs/user-guide.md#6-tables-for-reporting) lists the columns.

## Power BI dashboard

One page over all recordings of a study, built on the two tables above.

![The Power BI dashboard: totals, labelled events per recording, the saccade main sequence, event rates and the recordings table](docs/power-bi-dashboard.png)

(The picture shows 12 made-up recordings.)

- **Totals**: recordings, how many are reviewed, labelled events, valid
  recording time.
- **Labelled events per recording**, by event type.
- **Main sequence**: saccade peak speed against amplitude, one dot per saccade.
- **Events per minute** of valid recording, by type. Only reviewed recordings
  count, because the others are not fully labelled.
- **Recordings**: valid time, events and review status of each.
- Filters for event type, eye and review status.

It is a Power BI project ([PBIP](https://learn.microsoft.com/power-bi/developer/projects/projects-overview)):
plain text files in `powerbi/`, so every change shows in the history. To open
it, install Power BI Desktop (free, Windows) and open `powerbi\EyeEvents.pbip`,
then press **Refresh**.

By default it reads the made-up tables in `powerbi/sample-data` from GitHub;
the first refresh asks how to connect: choose **Anonymous**. To use your own
recordings, export the tables (Ctrl+E), then in Power BI choose
**Transform data > Edit parameters** and set **DataFolder** to your results
folder, for example `C:\study\Results`. The parameter takes a folder on the
computer or a web address.

The made-up tables are written by the program's own export:

```powershell
uv run python tools\make_demo_data.py powerbi\sample-data
```

## Standalone Windows program

```powershell
powershell -ExecutionPolicy Bypass -File tools\build_windows_app.ps1
```

collects the program with PyInstaller and writes
`dist\Eye-Event-Labeler-<version>-windows.zip`. Unzipped on another computer,
`Eye Event Labeler.exe` in it starts the window; Python is not needed there.
The many files PyInstaller makes go to a work folder in the temporary folder
of the user, not into the project folder. The program is not signed, so
Windows asks for confirmation the first time it is started.

## Development

```powershell
uv run pytest
```

```powershell
uv run ruff check
```

```powershell
uv run ruff format --check
```

Python 3.11 or newer; the tests were run on 3.11, 3.12 and 3.14.

- `tests/test_matlab_parity.py` compares the engine with MATLAB V12 results
  stored in `tests/data/matlab_v12_reference.mat`. That file holds a made-up
  recording, no participant data. `tools/make_matlab_reference.m` rebuilds it
  in MATLAB.
- `tests/test_legacy.py` imports two label files written by MATLAB on that
  recording: one as V11 saved them (with GUI handles, and the mistakes V11
  allowed), one autosaved by V12 (`tools/make_legacy_fixtures.m`).
- `tests/test_analysis.py` compares the fitted line of the peak speed against
  amplitude plot, and which events are left out of it, with MATLAB V12 on eight
  sets of made-up events (`tools/make_analysis_reference.m`).
- `tests/test_gui_window.py` and `tests/test_gui_charts.py` drive the real
  windows (mouse clicks, keys, menus) without a screen, so they also run on a
  machine with no display.

[CHANGELOG.md](CHANGELOG.md) lists what each version brought.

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
        windowed.py     the eyelabel-gui command: the window without a console
        main_window.py  menus, keys, status bar, opening and saving
        plots.py        the three plots, labels and selection
        charts.py       the analysis plots, each in its own window
        side_panel.py   event buttons, measurements, navigation, counts
        dialogs.py      the Open recording dialog
        text.py         the words and numbers shown
        theme.py        colours and look
docs/               the user guide and its pictures
tests/              unit tests, window tests and the MATLAB parity tests
tools/              the standalone program build; the demo tables; MATLAB scripts that write the test reference files
powerbi/            the Power BI dashboard (PBIP project) and its made-up sample tables
```

## Data

Recordings, results and exported tables are never committed (see `.gitignore`).
The only tables in the repository are the made-up ones in `powerbi/sample-data`.

## License

MIT, see [LICENSE](LICENSE).
