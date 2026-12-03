# Eye Event Labeler: user guide

Eye Event Labeler shows a Tobii gaze recording one time window at a time. You
mark the start and the end of an eye movement, give it a type (saccade, smooth
pursuit, fixation, OKN, ...), and the program measures it from the data:
duration, amplitude, peak speed, peak acceleration.

1. [Start the program](#1-start-the-program)
2. [Open a recording](#2-open-a-recording)
3. [Label events](#3-label-events)
4. [Sessions and review status](#4-sessions-and-review-status)
5. [Analysis plots](#5-analysis-plots)
6. [Tables for reporting](#6-tables-for-reporting)
7. [Labels made with the MATLAB GUI](#7-labels-made-with-the-matlab-gui)
8. [Commands](#8-commands)
9. [Settings file](#9-settings-file)
10. [Coming from the MATLAB GUI](#10-coming-from-the-matlab-gui)
11. [If something goes wrong](#11-if-something-goes-wrong)

## 1. Start the program

There are three ways. They open the same window.

### The standalone program

For a computer without Python. Unzip `Eye-Event-Labeler-<version>-windows.zip`
anywhere and double-click `Eye Event Labeler.exe` in the folder. Keep the
folder together: the program needs the files next to it.

The program is not signed. The first time, Windows may show "Windows protected
your PC"; choose **More info**, then **Run anyway**.

The zip is made with `tools\build_windows_app.ps1` (see the README).

### From the project folder

Needs [uv](https://docs.astral.sh/uv/). Double-click `Eye Event Labeler.cmd`.
The first start downloads Python and the packages and takes a minute; later
starts take a few seconds. A console window shows while the program starts and
closes by itself.

### As a Python package

After `uv sync` (or after installing the package with pip) there are two
commands:

| Command | What it is |
| --- | --- |
| `eyelabel-gui` | the window, without a console window; the terminal is free again at once |
| `eyelabel` | the window, with messages in the terminal, and the other commands ([section 8](#8-commands)) |

Both take the same two things, and both are optional:

```powershell
eyelabel-gui C:\data\CircleMaze_Sub01.mat --settings C:\data\eyelabel.toml
```

From the project folder, put `uv run` in front (`uv run eyelabel`).

## 2. Open a recording

### What a recording file is

A MATLAB `.mat` file with one struct array, one element per trial. Each trial
has `UserVars.Tobii_Gaze`: a matrix with one column per sample, holding the
horizontal position, vertical position and pupil size of each eye and the time
stamp of the eye tracker. The trials are joined into one continuous recording.
This is the same file the MATLAB GUI reads.

### With a settings file

Copy `eyelabel.example.toml` to `eyelabel.toml` and set the subject id and the
recording file. The program opens that recording at once when the settings
file is

- in the folder the program is started from, or
- next to `Eye Event Labeler.exe` (standalone program), or
- given with `--settings`, or
- chosen with **File > Open settings file**.

A settings file is the way to keep screen size, filter and event types the
same for a whole study. [Section 9](#9-settings-file) lists every value.

### Without a settings file

The window opens empty. **File > Open recording** (Ctrl+O) asks for the
recording file, the subject id, the eye and the results folder. The subject id
is proposed from the file name and the results folder is proposed next to the
recording. Everything else keeps its default value.

## 3. Label events

![The labelling window](labelling-window.png)

The window shows horizontal position, vertical position and pupil size. The
red line on the two position plots is the gaze speed (right axis). Where there
is no valid gaze the lines have a gap. A labelled event is a coloured band on
all three plots, with its type on top.

1. Click the start of an event in any of the three plots, then its end (either
   order). Only the time of a click is used, snapped to the nearest sample. The
   panel on the right shows the numbers of the selection at once.
2. Press an event button, or its number key.

Good to know:

- A start point survives going to another window, so an event can cross a
  window edge.
- Labelling the same two samples again changes the type.
- The plot you click on is remembered. "Amplitude on plot" and "Mean velocity
  on plot" are measured on it; the 2D numbers do not depend on it.
- An event over invalid data is kept, with a dash for what cannot be measured.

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
| Ctrl+S | save now |
| F1 | help |

## 4. Sessions and review status

Labels are saved after every change. Closing the window loses nothing; the
status bar shows the time of the last save. Each start of the program writes
its own file:

```
<results folder>/<subject id>/tmpResults/Session_<start time>.json
```

**Continue last session** (Ctrl+L) loads the labels of the newest earlier
session of this subject and goes to the window it was on. Only the labels are
taken from the file. Their numbers are measured again from the recording, so
they always match the current settings.

**File > Show results folder** opens the folder with the session files.

A session file holds the labels with their numbers, the window that was on
screen, the review status, the settings used and a few facts about the
recording (length, valid recording time). It does not hold the recording, so
it stays small (about 200 kB for 300 labels). It is plain JSON: sample indices
count from 0, `end_index` is the last sample of an event, and a number that
could not be measured is `null`.

Every recording has a review status:

| Status | Meaning |
| --- | --- |
| Not started | no labels yet |
| In progress | has labels |
| Reviewed | marked as finished with Ctrl+R; a later change to the labels removes the mark |

## 5. Analysis plots

**Plot event** (Ctrl+P) shows the selection, or else the last label, close up:
the trace of the plot it was selected on, the 2D speed on the right axis, the
peak speed and the mid point of the event. While it is open it follows the
selection.

![One saccade close up: position and 2D speed](event-close-up.png)

**Analysis > Peak speed vs amplitude** (Ctrl+M) plots the peak 2D speed of
every event of one type against its 2D amplitude, with a fitted straight line.
Events whose distance from the line is an outlier (more than 3 scaled MAD from
the median distance) are drawn hollow and left out of the line. Events over
invalid data have no amplitude or speed; the line under the plot says how many
were not shown.

![Peak speed against amplitude for the saccades, with the fitted line](peak-speed-vs-amplitude.png)

Both windows have a **Save picture** button (PNG, twice the screen resolution).

## 6. Tables for reporting

**Export tables** (Ctrl+E, or `eyelabel export`) writes two files into the
results folder, for all recordings in it:

| File | One row per | Linked by |
| --- | --- | --- |
| `recordings.csv` | recording | `recording_id` (unique) |
| `events.csv` | labelled event | `recording_id` |

`recording_id` is the subject id and the eye, for example `Sub01_left`. For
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
decimal sign and 6 decimals. A number that could not be measured is an empty
cell.

## 7. Labels made with the MATLAB GUI

**File > Import MATLAB labels** (or `eyelabel import-matlab old_labels.mat`)
reads a label file written by the MATLAB GUI (V10, V11 or V12) and saves its
labels as a session, so the work continues from there. The old file is only
read. From each old label the type, the two samples and the plot are kept;
every number is measured again from the recording. The program reports what it
did with each label:

- the labels must belong to the open recording (the time axis is compared),
  otherwise nothing is imported;
- a label saved twice is kept once;
- a selection made right to left is put in order;
- the same samples in two lists keep the first type, and the conflict is listed;
- a label that cannot be used (one sample, outside the recording) is left out,
  with the reason.

## 8. Commands

Every command reads `eyelabel.toml` of the current folder, or the file given
with `--settings`. `eyelabel <command> --help` shows the options.

| Command | What it does |
| --- | --- |
| `eyelabel` or `eyelabel label [recording]` | open the labelling window |
| `eyelabel info [recording]` | summary of the recording: trials, samples, sampling rate, share of invalid gaze, number of windows |
| `eyelabel sessions` | the saved sessions of the subject: when saved, number of labels, review status, window |
| `eyelabel export [--out folder]` | write `recordings.csv` and `events.csv` |
| `eyelabel plot [--type Saccade] [--session file]` | peak speed against amplitude from a saved session, without opening the recording |
| `eyelabel import-matlab labels.mat [recording]` | turn a MATLAB label file into a session |
| `eyelabel --version` | the version |

## 9. Settings file

`eyelabel.toml` is a text file. A value that is left out keeps its default. A
relative path is taken from the folder of the settings file. A misspelled
section or key is reported, not ignored.

| Section | Key | Default | Meaning |
| --- | --- | --- | --- |
| `[subject]` | `id` | `"Subject"` | subject id; also the name of the results folder of the subject |
| | `data_file` | | the recording (`.mat`) |
| | `data_variable` | | name of the variable in the file; only needed if the file holds several |
| | `eye` | `"left"` | `"left"` or `"right"` |
| | `drop_last_trials` | `1` | trials ignored at the end of the recording |
| `[screen]` | `width_cm` | `54` | width of the monitor |
| | `height_cm` | `30` | height of the monitor |
| | `eye_distance_cm` | `58` | distance from the eye to the monitor |
| | `degree_conversion` | `"atan"` | `"atan"` (exact) or `"linear"` (as in the MATLAB GUI V11) |
| `[filter]` | `sgolay_order` | `2` | order of the Savitzky-Golay filter |
| | `sgolay_window` | `11` | its window in samples, odd |
| | `gap_factor` | `1.5` | a time step this many times the median step is a gap |
| `[display]` | `window_seconds` | `2.0` | length of a window |
| | `window_overlap_seconds` | `0.0` | overlap between windows |
| `[events]` | `types` | Saccade, Smooth, Fixation, OKN, SaccSmooth, Noise | the event buttons, in this order; the first 9 have a number key |
| `[results]` | `root` | `"Results"` | results folder; sessions go to `<root>/<id>/tmpResults` |

## 10. Coming from the MATLAB GUI

The workflow, the settings and the numbers are those of the MATLAB GUI V12.
The engine is tested against MATLAB V12 output and agrees to rounding error.

| MATLAB GUI (V12) | Here |
| --- | --- |
| edit `eyeConfig_v12.m` | `eyelabel.toml`, or File > Open recording; no code is edited |
| event buttons | the same buttons, and the keys 1 to 9 |
| Next, Back; arrow keys | the same, and Home, End, Ctrl+G |
| right-click or Esc cancels the selection | the same |
| Undo | Undo (Ctrl+Z) |
| Plot | Plot event (Ctrl+P); the plot follows the selection while it is open |
| Load&Jump | Continue last session (Ctrl+L) |
| `Sacc_Plot_v12`, `Smooth_Plot_v12`, `OKN_Plot_v12` | Analysis > Peak speed vs amplitude (Ctrl+M), for any event type |
| autosave `tmpResults\Data_<time>.mat` | autosave `tmpResults\Session_<time>.json`, same folder |
| Close&Save writes `<subject>_labelled.mat` | not needed: closing the window is enough. The numbers of all recordings are written with Export tables |
| label files of V10, V11, V12 | File > Import MATLAB labels |

New here: the review status, the tables for reporting, going to a window by
number, saving a plot as a picture, and the commands that work without a
window.

Not here: a `.mat` file with the recording, the filtered traces and the labels
together, as Close&Save wrote it. The session file and the two tables hold the
labels and every number measured from them.

## 11. If something goes wrong

**A terminal window flashes when `eyelabel-gui` starts.** This happens in an
environment that uv made from a Python it installed itself: there
`pythonw.exe` starts the console version of Python (seen with uv 0.11). The
program moves to a process without a console at once, so the terminal window
is gone again within a fraction of a second. `Eye Event Labeler.cmd` and the
standalone program do not show it.

**"Windows protected your PC".** The standalone program is not signed. Choose
More info, then Run anyway.

**The window takes several seconds to open.** The first start after installing
or unzipping is the slowest, because Windows checks the new files.

**Settings not opened.** The message names the section, the key or the value
that is wrong. Compare with `eyelabel.example.toml`.

**The recording is not opened.** The message says what is missing in the file.
If the file holds several variables, set `data_variable`.

**Tables not exported.** A table that is open in Excel cannot be replaced.
Close it there and export again.

**An "Unexpected error" box.** It is a programming error. The labels are saved
after every change, so nothing labelled so far is lost. Please report the text
of the box.
