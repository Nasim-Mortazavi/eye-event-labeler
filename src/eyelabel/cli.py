"""Command line: ``eyelabel``.

    eyelabel                                  open the labelling window
    eyelabel label [--settings eyelabel.toml] [recording.mat]
    eyelabel info [--settings eyelabel.toml] [recording.mat]
    eyelabel sessions [--settings eyelabel.toml]
    eyelabel export [--settings eyelabel.toml] [--out folder]
    eyelabel plot [--type Saccade] [--session file.json] [--settings eyelabel.toml]
    eyelabel import-matlab old_labels.mat [recording.mat] [--settings eyelabel.toml]
    eyelabel --version

Without ``--settings``, the file ``eyelabel.toml`` of the current folder is used
if there is one.
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from eyelabel import __version__
from eyelabel.errors import EyeLabelError, SessionError
from eyelabel.export import export_tables
from eyelabel.kinematics import compute_kinematics
from eyelabel.legacy import import_legacy_labels
from eyelabel.recording import load_recording
from eyelabel.session import Session
from eyelabel.settings import Settings
from eyelabel.storage import SessionStore, list_session_files, read_session
from eyelabel.windowing import WindowLayout

DEFAULT_SETTINGS_FILE = "eyelabel.toml"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="eyelabel", description="Hand-label eye-movement events on Tobii gaze recordings."
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("-v", "--verbose", action="store_true", help="show progress messages")
    parser.set_defaults(run=_run_label, settings=None, recording=None)
    commands = parser.add_subparsers(dest="command", metavar="command")

    label = commands.add_parser("label", help="open the labelling window (the default)")
    label.add_argument("recording", nargs="?", type=Path, help="recording .mat file")
    _add_settings_option(label)
    label.set_defaults(run=_run_label)

    info = commands.add_parser("info", help="summarise a recording without opening a window")
    info.add_argument("recording", nargs="?", type=Path, help="recording .mat file")
    _add_settings_option(info)
    info.set_defaults(run=_run_info)

    sessions = commands.add_parser("sessions", help="list the saved sessions of the subject")
    _add_settings_option(sessions)
    sessions.set_defaults(run=_run_sessions)

    export = commands.add_parser(
        "export",
        help="write the recording and event tables of all recordings (for reporting)",
        description=(
            "Write recordings.csv (one row per recording) and events.csv (one row per "
            "event) from the newest saved session of every recording in the results "
            "folder. The two tables are linked by recording_id."
        ),
    )
    export.add_argument("--out", type=Path, help="folder for the tables (default: results folder)")
    _add_settings_option(export)
    export.set_defaults(run=_run_export)

    plot = commands.add_parser(
        "plot",
        help="peak speed against amplitude for one event type, from a saved session",
        description=(
            "Show peak speed against amplitude for the events of one type, with a fitted "
            "line. Uses the newest saved session of the subject, or the session file given."
        ),
    )
    plot.add_argument("--type", dest="event_type", help="event type (default: the first type)")
    plot.add_argument("--session", type=Path, help="session file (default: the newest)")
    _add_settings_option(plot)
    plot.set_defaults(run=_run_plot)

    importer = commands.add_parser(
        "import-matlab",
        help="turn a label file of the MATLAB GUI (V10, V11, V12) into a session",
        description=(
            "Read the labels of an old .mat label file, check them against the recording, "
            "measure them again and save them as a session. The old file is not changed."
        ),
    )
    importer.add_argument("labels", type=Path, help="label file written by the MATLAB GUI")
    importer.add_argument("recording", nargs="?", type=Path, help="recording .mat file")
    _add_settings_option(importer)
    importer.set_defaults(run=_run_import)
    return parser


def _add_settings_option(command: argparse.ArgumentParser) -> None:
    command.add_argument(
        "--settings",
        type=Path,
        help=f"settings file (default: {DEFAULT_SETTINGS_FILE} in the current folder, if present)",
    )


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(levelname)s: %(message)s",
    )
    try:
        return int(args.run(args))
    except EyeLabelError as exc:
        print(f"eyelabel: {exc}", file=sys.stderr)
        return 2


def find_settings_file(settings_file: Path | None) -> Path | None:
    """The settings file given, else eyelabel.toml of the current folder, else None."""
    if settings_file is None and Path(DEFAULT_SETTINGS_FILE).is_file():
        return Path(DEFAULT_SETTINGS_FILE)
    return settings_file


def load_settings(settings_file: Path | None, recording: Path | None = None) -> Settings:
    """Settings from the given file, else from eyelabel.toml here, else the defaults."""
    settings_file = find_settings_file(settings_file)
    settings = Settings() if settings_file is None else Settings.from_toml(settings_file)
    if recording is not None:
        settings = replace(settings, data_file=recording)
    return settings


def _run_label(args: argparse.Namespace) -> int:
    # Qt is only loaded here, so the other commands work without a display
    from eyelabel.gui.app import run

    return run(find_settings_file(args.settings), args.recording)


def _run_info(args: argparse.Namespace) -> int:
    settings = load_settings(args.settings, args.recording)
    recording = load_recording(settings)
    kinematics = compute_kinematics(recording, settings)
    layout = WindowLayout.from_settings(recording.n_samples, recording.sampling_rate, settings)
    m = kinematics.measurements
    print(recording.summary())
    print(f"duration      {recording.duration:.1f} s")
    print(f"eye           {recording.eye}")
    print(f"windows       {layout.count} of {settings.window_seconds:g} s")
    print(
        f"screen        {m.monitor_width_cm:g} x {m.monitor_height_cm:g} cm at "
        f"{m.eye_monitor_distance_cm:g} cm ({m.theta_x_deg:.1f} x {m.theta_y_deg:.1f} deg, "
        f"{m.degree_conversion})"
    )
    print(f"filter        Savitzky-Golay, order {m.sgolay_order}, {m.sgolay_window} samples")
    return 0


def _run_sessions(args: argparse.Namespace) -> int:
    settings = load_settings(args.settings)
    files = list_session_files(settings.session_dir)
    if not files:
        print(f"No saved sessions for {settings.subject_id} in {settings.session_dir}")
        return 0
    print(f"Saved sessions of {settings.subject_id} in {settings.session_dir}")
    for path in files:
        try:
            saved = read_session(path)
        except SessionError as exc:
            print(f"  {exc}")
            continue
        print(
            f"  {path.name}  saved {saved.saved_at.replace('T', ' ')}  "
            f"{len(saved.events)} label(s)  {saved.review_status}  "
            f"window {saved.current_window} of {saved.window_count}"
        )
    return 0


def _run_export(args: argparse.Namespace) -> int:
    settings = load_settings(args.settings)
    report = export_tables(settings.results_root, args.out)
    print(report.summary())
    return 0 if report.sessions else 1


def _run_plot(args: argparse.Namespace) -> int:
    settings = load_settings(args.settings)
    path = args.session
    if path is None:
        files = list_session_files(settings.session_dir)
        if not files:
            raise SessionError(
                f"No saved sessions for {settings.subject_id} in {settings.session_dir}"
            )
        path = files[-1]
    saved = read_session(path)
    used = {event.type for event in saved.events}
    types = (*settings.event_types, *sorted(used - set(settings.event_types)))
    event_type = args.event_type or types[0]
    if event_type not in types:
        raise EyeLabelError(f'No event type "{event_type}". Choose one of: {", ".join(types)}.')
    from eyelabel.gui.app import run_main_sequence  # Qt is only loaded here

    return run_main_sequence(saved, types, event_type)


def _run_import(args: argparse.Namespace) -> int:
    settings = load_settings(args.settings, args.recording)
    session = Session.from_settings(settings)
    report = import_legacy_labels(args.labels, session, SessionStore.for_settings(settings))
    print(report.summary())
    return 0 if report.labels else 1


if __name__ == "__main__":
    raise SystemExit(main())
