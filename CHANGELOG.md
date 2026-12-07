# Changelog

What changed in each version. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); version numbers follow
[Semantic Versioning](https://semver.org/).

## [0.1.0] - not released yet

The first version: the MATLAB "eye event selection" GUI (V12) in Python, with
the same workflow, the same settings and the same numbers.

### Added

- **Settings file** `eyelabel.toml` with everything `eyeConfig_v12.m` held:
  subject, eye, screen geometry, filter, window length, event types, results
  folder. Wrong sections, keys and values are reported.
- **Engine**: reading a Tobii recording (`.mat`), joining its trials,
  Savitzky-Golay filtering run by run, degrees, velocity, acceleration, and
  the measurements of an event. Tested against MATLAB V12 output; agrees to
  rounding error.
- **Sessions**: labels are saved after every change, one JSON file per start
  of the program, written so that a crash cannot leave half a file. Continue
  from the last session, undo, and a review status for each recording.
- **Labelling window**: three plots with the gaze speed, selection by two
  clicks, event buttons and number keys, navigation by keys, measurements of
  the selection, counts by type, help, and an Open recording dialog for work
  without a settings file.
- **Analysis plots**: one event close up, and peak speed against amplitude
  with a fitted line and outliers left out as in MATLAB V12. Both can be saved
  as a picture.
- **Tables for reporting**: `recordings.csv` (one row per recording) and
  `events.csv` (one row per event), linked by `recording_id`, for all
  recordings in the results folder.
- **Import of MATLAB label files** (V10, V11, V12), with a report of what was
  done with each label.
- **Commands** without a window: `eyelabel info`, `sessions`, `export`,
  `plot`, `import-matlab`.
- **Start without a console**: the `eyelabel-gui` command, the launcher
  `Eye Event Labeler.cmd`, and a script that builds a standalone Windows
  program for computers without Python.
- **User guide** (`docs/user-guide.md`).
- **Power BI dashboard** (`powerbi/EyeEvents.pbip`): one page over all
  recordings, built on `recordings.csv` and `events.csv`, with made-up sample
  tables written by `tools/make_demo_data.py`.

### Different from the MATLAB GUI

- No code is edited to label another subject.
- Autosaves are JSON files (`Session_<time>.json`), in the folder V12 used.
- There is no Close&Save: closing the window is enough. The numbers of all
  recordings are written with Export tables. A `.mat` file with the recording,
  the filtered traces and the labels together is not written.
- New: review status, tables for reporting, going to a window by number,
  number keys for the event types.
